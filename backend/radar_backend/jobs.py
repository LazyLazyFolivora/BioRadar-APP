from __future__ import annotations

import asyncio
import contextlib
import logging
import time
from copy import deepcopy
from datetime import timedelta

from fastapi import HTTPException
from sqlalchemy import and_, case, func, or_, select, text, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.exc import SQLAlchemyError

from .card_contract import BEIJING
from .config import Configuration
from .content_moderation import ModerationHold, check_content_moderation
from .errors import PipelineError
from .generation import Pipeline
from .job_progress import JobProgress, close_progress, current_progress, report_stage
from .storage import (
    AdminAudit,
    Content,
    ContentCitation,
    ContentRevision,
    Database,
    GenerationJob,
    SchedulerUser,
    new_id,
    now,
)
from .upstream import digest
from .workers import TRANSIENT_DATABASE_ERRORS

logger = logging.getLogger(__name__)


class Jobs:
    def __init__(self, db: Database, config: Configuration):
        self.db, self.config = db, config
        self._progress_saved = {}

    def submit(
        self,
        *,
        kind: str,
        owner: str | None,
        prompt: str,
        scope: dict,
        key: str,
        as_of_date: str | None = None,
        topic_id: str | None = None,
        recipe: dict | None = None,
        skill_id: str | None = None,
        preset_key: str | None = None,
        window: dict | None = None,
        date_range: dict | None = None,
        publication_mode: str = "manual",
        editorial_sources: list[dict] | None = None,
        retry_of: str | None = None,
        resume: bool = False,
        _session=None,
        _config=None,
    ) -> GenerationJob:
        if date_range is not None:
            from .schemas import DateRange
            window = DateRange.model_validate(date_range).window()
        config = _config or self.config.effective(self.db)
        identity = f"user:{owner}:{kind}" if owner else f"platform:{preset_key}:{kind}"
        request = {
            "kind": kind,
            "source": "user" if owner else "platform",
            "prompt": prompt,
            "scope": scope,
            "as_of_date": as_of_date,
            "topic_id": topic_id,
            "recipe": recipe,
            "window": window,
            "preset_key": preset_key,
            "publication_mode": publication_mode,
            "retry_of": retry_of,
        }
        if editorial_sources:
            request["editorial_sources"] = editorial_sources
        if resume:
            request["resume"] = True
        fingerprint = digest(request)
        with contextlib.nullcontext(_session) if _session is not None else self.db.session.begin() as session:
            # Serialize submissions by principal so the pending-job cap is effective under concurrency.
            session.execute(
                text("SELECT pg_advisory_xact_lock(hashtextextended(:key, 0))"),
                {"key": f"user:{owner}" if owner else identity},
            )
            existing = session.scalar(
                select(GenerationJob).where(
                    GenerationJob.idempotency_scope == identity, GenerationJob.idempotency_key == key
                )
            )
            if existing:
                if existing.request_hash != fingerprint:
                    raise HTTPException(409, "该幂等键已经用于不同的请求")
                return existing
            if owner:
                count = session.scalar(
                    select(func.count())
                    .select_from(GenerationJob)
                    .where(
                        GenerationJob.owner_user_id == owner, GenerationJob.status.in_(["queued", "running"])
                    )
                )
                if count >= config.policy.max_pending_per_user:
                    raise HTTPException(429, "等待中的任务较多，请完成后再提交")
            job = GenerationJob(
                kind=kind,
                owner_user_id=owner,
                topic_id=topic_id,
                idempotency_scope=identity,
                idempotency_key=key,
                request_hash=fingerprint,
                input_json={**request, "config": config.snapshot(kind, prompt, skill_id)},
            )
            session.add(job)
            session.flush()
            return job

    def claim(self, job_id: str | None = None) -> GenerationJob | None:
        with self.db.session.begin() as session:
            # Short transaction serializes admission across consumers, not task execution.
            session.execute(text("SELECT pg_advisory_xact_lock(48131621)"))
            settings = self.config.settings
            principal = func.coalesce(GenerationJob.owner_user_id, "platform")
            running = session.execute(
                select(principal, GenerationJob.kind, func.count()).where(
                    GenerationJob.status == "running", GenerationJob.lease_until >= now()
                ).group_by(principal, GenerationJob.kind)
            ).all()
            if sum(row[2] for row in running) >= settings.running_jobs_limit:
                return None
            counts = {}
            kinds = {"brief": 0, "topic": 0}
            for user, kind, count in running:
                counts[user] = counts.get(user, 0) + count
                kinds["brief" if kind == "brief" else "topic"] += count
            preferred = "brief" if kinds["brief"] / settings.model_brief_share <= kinds["topic"] / (1-settings.model_brief_share) else "topic"
            eligible = or_(
                and_(GenerationJob.status == "queued", GenerationJob.available_at <= now()),
                and_(GenerationJob.status == "running", GenerationJob.lease_until < now()),
            )
            excluded = [user for user, count in counts.items() if count >= settings.running_jobs_per_user]
            queue = case((GenerationJob.kind == "brief", "brief"), else_="topic")
            stmt = (select(GenerationJob).outerjoin(SchedulerUser, SchedulerUser.principal == principal)
                    .where(eligible, principal.not_in(excluded))
                    .order_by(case((queue == preferred, 0), else_=1),
                              case(counts, value=principal, else_=0) if counts else 0 + GenerationJob.attempt_count * 0,
                              SchedulerUser.last_served.asc().nulls_first(),
                              GenerationJob.created_at, GenerationJob.id))
            if job_id:
                stmt = stmt.where(GenerationJob.id == job_id)
            job = session.scalar(stmt.with_for_update(skip_locked=True, of=GenerationJob).limit(1))
            if not job:
                return None
            policy = job.input_json["config"]["policy"]
            if job.attempt_count >= policy["max_attempts"]:
                job.status, job.error_code = "failed", "attempts_exhausted"
                job.error_message, job.finished_at = "工作进程多次中断，重试次数已用尽", now()
                job.result_json = {
                    **job.result_json, **close_progress(job.result_json, job.error_message, "error", job.finished_at),
                }
                return None
            previous = job.result_json.get("progress") or {}
            job.result_json = {**job.result_json, "progress": {
                **previous, "budget_started_at": previous.get("budget_started_at") or now().timestamp()}}
            job.status = "running"
            user = job.owner_user_id or "platform"
            session.execute(insert(SchedulerUser).values(principal=user, last_served=now())
                            .on_conflict_do_update(index_elements=[SchedulerUser.principal],
                                                   set_={"last_served": now()}))
            job.attempt_count += 1
            job.lease_token = new_id()
            job.lease_until = now() + timedelta(seconds=policy["lease_seconds"])
            job.error_code = job.error_message = None
            session.flush()
            return job

    def record_progress(self, job: GenerationJob, progress: dict):
        from .response_cache import cache_for
        cache = cache_for(self.config.settings)
        if cache:
            cache.put(cache.key(["progress", job.id, job.lease_token]), progress, 120)
            # Persist a model reservation before the request even if the worker dies mid-call.
            reserve = (progress.get("active_call") or {}).get("channel") == "model"
            if not reserve and time.monotonic() - self._progress_saved.get(job.id, 0) < 5:
                return
        try:
            with self.db.session.begin() as session:
                session.execute(
                    update(GenerationJob)
                    .where(GenerationJob.id == job.id, GenerationJob.status == "running",
                           GenerationJob.lease_token == job.lease_token)
                    .values(result_json={"progress": progress})
                )
            self._progress_saved[job.id] = time.monotonic()
        except SQLAlchemyError as exc:
            logger.warning("job_id=%s event=progress_write_failed error_type=%s", job.id, type(exc).__name__)

    def renew(self, job: GenerationJob) -> bool:
        with self.db.session.begin() as session:
            current = session.scalar(
                select(GenerationJob).where(GenerationJob.id == job.id).with_for_update()
            )
            if current.status != "running" or current.lease_token != job.lease_token:
                return False
            current.lease_until = now() + timedelta(
                seconds=job.input_json["config"]["policy"]["lease_seconds"]
            )
            return True

    def finish(self, job: GenerationJob, output: dict):
        self._progress_saved.pop(job.id, None)
        with self.db.session.begin() as session:
            from .sync import assert_current_materials

            assert_current_materials(session, output.get("citations", []))
            current = session.scalar(
                select(GenerationJob).where(GenerationJob.id == job.id).with_for_update()
            )
            if current.status != "running" or current.lease_token != job.lease_token:
                return False  # A reclaimed worker can never publish stale work.
            if job.kind != "compile":
                draft, cards = output["draft"], output["citations"]
                numbers = {c["card_id"]: i + 1 for i, c in enumerate(cards)}
                body = "\n\n".join(
                    f"## {s['heading']}\n{s['text']} " + "".join(f"[{numbers[c]}]" for c in s["citation_ids"])
                    for s in draft["sections"]
                )
                if "paragraph_trace" in output:
                    body = "\n\n".join(s["text"] for s in draft["sections"])
                published = bool(job.owner_user_id)
                hold = None
                if not job.owner_user_id and job.input_json.get("publication_mode") == "auto":
                    try:
                        check_content_moderation(
                            draft["title"], draft["summary"], body, automatic=True,
                            review_medical=job.input_json["config"]["policy"].get("review_medical_phrases", False))
                        if job.input_json.get("editorial_sources"):
                            from .production import check_release

                            check_release(session, job, output)
                        elif job.kind == "brief":
                            from .publication import check_platform_brief_auto_approval

                            check_platform_brief_auto_approval(cards, output["review"], is_demo=output["is_demo"])
                        published = True
                    except ModerationHold as exc:
                        hold = exc.detail
                content = Content(
                    kind=job.kind,
                    source=job.input_json["source"],
                    owner_user_id=job.owner_user_id,
                    topic_id=job.topic_id,
                    requested_at=job.created_at,
                    input_scope=job.input_json["scope"],
                    is_demo=output["is_demo"],
                    status="published" if published else "draft",
                    published_at=now() if published else None,
                    dedupe_key=digest(
                        [(c["card_id"], c.get("card_revision"), c.get("evidence_version_id")) for c in cards]
                    ),
                )
                session.add(content)
                session.flush()
                if hold:
                    session.add(AdminAudit(actor="system:worker", action="publication.held",
                                           object_id=content.id, details={"reason": hold}))
                dates = [str(c["as_of_date"]) for c in cards if c.get("as_of_date")]
                from .reader_metadata import project_cards

                session.add(
                    ContentRevision(
                        content_id=content.id,
                        revision=1,
                        title=draft["title"],
                        summary=draft["summary"],
                        body=body,
                        sections_json=draft["sections"],
                        subject_tags=draft["tags"],
                        document_json={**project_cards(cards), "paragraph_trace": output.get("paragraph_trace", []), **(
                            {"media_sections": output["media_sections"]} if "media_sections" in output else {}
                        )},
                        as_of_date=min(dates) if dates else None,
                        coverage_json={
                            "sources": output["query"]["coverage"],
                            "gaps": output["query"]["gaps"],
                            "stop_reason": output["query"]["stop_reason"],
                            "is_demo": output["is_demo"],
                            "review": output["review"],
                        },
                    )
                )
                session.flush()
                for card in cards:
                    session.add(
                        ContentCitation(
                            content_id=content.id,
                            revision=1,
                            citation_no=numbers[card["card_id"]],
                            upstream_card_id=card["card_id"],
                            upstream_card_revision=card.get("card_revision"),
                            evidence_version_id=card.get("evidence_version_id"),
                            result_nature=card["result_nature"],
                            snapshot_json=card,
                        )
                    )
                current.result_content_id = content.id
                from .documents import notify_publication

                session.flush()
                notify_publication(session, content)
            current.status, current.finished_at = "succeeded", now()
            current.result_json = {
                **output, **close_progress(getattr(job, "_last_progress", current.result_json), "结果已保存", "ok", current.finished_at),
            }
            current.lease_token = current.lease_until = None
            if job.owner_user_id and job.kind != "compile":
                from .user_content import on_user_generated
                session.flush()
                on_user_generated(self.db, session, current, content, self.config.settings)
            return True

    def fail(self, job: GenerationJob, exc: PipelineError):
        self._progress_saved.pop(job.id, None)
        with self.db.session.begin() as session:
            current = session.scalar(
                select(GenerationJob).where(GenerationJob.id == job.id).with_for_update()
            )
            if current.status != "running" or current.lease_token != job.lease_token:
                return
            policy = job.input_json["config"]["policy"]
            retry = exc.retryable and current.attempt_count < policy["max_attempts"]
            current.status = "queued" if retry else "failed"
            current.error_code, current.error_message = exc.code, exc.message
            stopped_at = now()
            message = "本次尝试失败，等待重试" if retry else "生成失败"
            current.result_json = {**exc.details, **close_progress(getattr(job, "_last_progress", current.result_json), message, "error", stopped_at)}
            current.available_at = stopped_at + timedelta(
                seconds=policy["retry_delay_seconds"] * current.attempt_count
            )
            current.finished_at = None if retry else stopped_at
            current.lease_token = current.lease_until = None
            logger.info("job_id=%s event=job_finished status=%s error_code=%s", job.id, current.status, exc.code)


async def run_one(jobs: Jobs, pipeline: Pipeline, job_id: str | None = None) -> bool:
    job = await asyncio.to_thread(jobs.claim, job_id)
    if not job:
        return False

    async def heartbeat():
        while True:
            await asyncio.sleep(max(1, job.input_json["config"]["policy"]["lease_seconds"] // 3))
            if not await asyncio.to_thread(jobs.renew, job):
                raise PipelineError("lease_lost", "任务租约已由另一工作进程接管")

    async def execute():
        from .model_admission import research_identity
        from .research_store import TaskStore, research_store
        identity_token = research_identity.set((job.owner_user_id or "platform",
                                                "brief" if getattr(job, "kind", None) == "brief" else "topic"))
        # Overall execution is independent of search and individual request timeouts.
        deadline = job.input_json["config"]["policy"].get("task_timeout_seconds", 0)

        if not deadline:
            from .editorial import profile
            data = job.input_json
            deep = any(t in data.get("prompt", "") for t in ("深度报告", "深度研报")) or len(
                (data.get("recipe") or {}).get("questions", [])) >= 5
            deadline = profile(data.get("kind"), deep)[6]

        async def save(progress):
            await asyncio.to_thread(jobs.record_progress, job, deepcopy(progress))

        progress = JobProgress(job.id, job.attempt_count, save)
        previous = (getattr(job, "result_json", None) or {}).get("progress") or {}
        deadline = progress.resume_budget(previous, deadline, now().timestamp())
        token = current_progress.set(progress)
        store = (TaskStore(jobs.config.settings.research_store_dir, job.id, job.input_json)
                 if hasattr(jobs, "config") else None)
        store_token = research_store.set(store)
        try:
            if deadline <= 0:
                raise PipelineError("task_timeout", "任务累计时限已用尽")
            async with asyncio.timeout(deadline):
                progress.log("job_claimed")
                await progress.event("worker 已领取任务")
                payload = job.input_json
                if payload.get("preset_key") == "regulatory-daily" and not payload.get("as_of_date"):
                    payload = {**payload, "as_of_date": job.created_at.astimezone(BEIJING).date().isoformat()}
                output = None
                if store:
                    effective = await asyncio.to_thread(jobs.config.effective, jobs.db)
                    if payload["config"].get("connection_fingerprint") in (None, effective.connection_fingerprint):
                        output = await asyncio.to_thread(store.read, "output")
                if output is None:
                    output = await pipeline.run(payload, job.owner_user_id or "platform")
                    if store:
                        await asyncio.to_thread(store.write, "output", output)
                await report_stage("persist", "正在保存生成结果和引用")
                return output
        finally:
            job._last_progress = {"progress": deepcopy(progress.state)}
            current_progress.reset(token)
            research_identity.reset(identity_token)
            research_store.reset(store_token)

    pulse = asyncio.create_task(heartbeat())
    work = asyncio.create_task(execute())
    try:
        done, _ = await asyncio.wait({pulse, work}, return_when=asyncio.FIRST_COMPLETED)
        if pulse in done:
            await pulse
        output = await work
        if await asyncio.to_thread(jobs.finish, job, output):
            logger.info("job_id=%s event=job_finished status=succeeded", job.id)
    except PipelineError as exc:
        await asyncio.to_thread(jobs.fail, job, exc)
    except TimeoutError:
        await asyncio.to_thread(jobs.fail, job, PipelineError("task_timeout", "任务累计时限已用尽，保留已完成阶段"))
    except TRANSIENT_DATABASE_ERRORS:
        # A transient database failure is not a bad generation result. Keep the
        # lease-fenced task recoverable instead of recording a terminal internal_error.
        raise
    except Exception:
        logger.exception("Generation failed job_id=%s", job.id)
        await asyncio.to_thread(
            jobs.fail, job, PipelineError("internal_error", "任务处理失败，请查看服务端日志")
        )
    finally:
        for task in (pulse, work):
            task.cancel()
            with contextlib.suppress(asyncio.CancelledError, Exception):
                await task
    return True
