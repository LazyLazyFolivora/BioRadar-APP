"""A mobile stream is a subscriber. Only the worker owns the upstream session."""

import asyncio
import json
import logging
import time
from datetime import timedelta

import httpx
from fastapi import HTTPException
from sqlalchemy import delete, func, select, text, update
from sqlalchemy.orm import defer

from .ask_history import EXPIRED, History, owned, resumable
from .storage import AskRun, AskTurn, now

log = logging.getLogger(__name__)
ACTIVE = ("queued", "running")
MAX_AGE = timedelta(minutes=4)
ERRORS = {
    404: "问答不存在",
    409: "这段对话正在处理，请稍后重试",
    410: EXPIRED,
    429: "问雷达繁忙，请稍后重试",
    503: "问雷达服务暂不可用",
    504: "本次问答超时，请重新提问",
}


def _question_parts(raw):
    # Existing encrypted jobs contain plain UTF-8. The binary prefix cannot occur in UTF-8.
    if raw.startswith(b"\xffv1"):
        return tuple(json.loads(raw[3:]))
    return raw.decode(), ""


class Runs(History):
    def submit(self, owner, run_id, question, thread_id, user_profile=""):
        with self.db.session.begin() as session:
            # Serialize duplicate submits, including races between two API processes.
            session.execute(
                text("SELECT pg_advisory_xact_lock(hashtextextended(:owner, 1206))"), {"owner": owner}
            )
            existing = session.get(AskRun, run_id)
            if existing:
                if existing.user_id != owner:
                    raise HTTPException(404, "问答不存在")
                original = existing.thread_id if existing.turn_number != 1 else None
                if (_question_parts(self.box.decrypt(existing.question)) != (question, user_profile)
                        or original != thread_id):
                    raise HTTPException(409, "请求编号已使用")
                return
            if thread_id:
                thread = owned(session, owner, thread_id)
                if not resumable(thread):
                    raise HTTPException(410, EXPIRED)
            if session.scalar(
                select(AskRun.id)
                .where(
                    AskRun.user_id == owner, AskRun.status.in_(ACTIVE), AskRun.created_at > now() - MAX_AGE
                )
                .limit(1)
            ):
                raise HTTPException(409, "已有问答正在处理，请等待完成或主动停止")
            session.add(
                AskRun(
                    id=run_id,
                    user_id=owner,
                    question=self.box.encrypt(b"\xffv1" + json.dumps([question, user_profile], ensure_ascii=False).encode()
                                              if user_profile else question.encode()),
                    thread_id=thread_id,
                )
            )

    def read_run(self, owner, run_id=None, *, include_question=True, decrypt_preview=None):
        with self.db.session() as session:
            query = select(AskRun).where(AskRun.user_id == owner)
            if not include_question:
                query = query.options(defer(AskRun.question, raiseload=True))
            if run_id:
                query = query.where(AskRun.id == run_id)
            row = session.scalar(query.order_by(AskRun.created_at.desc()).limit(1))
            if not row:
                if run_id:
                    raise HTTPException(404, "问答不存在")
                return None
            result = dict(
                request_id=row.id,
                status=row.status,
                conversation_id=row.thread_id,
            )
            if include_question:
                result["question"] = _question_parts(self.box.decrypt(row.question))[0]
            if row.status in ACTIVE and row.created_at <= now() - MAX_AGE:
                return dict(result, status="failed", error=504, message=ERRORS[504])
            if row.status == "succeeded" and run_id:
                turn = session.get(AskTurn, (row.thread_id, row.turn_number))
                if not turn:
                    raise HTTPException(404, "对话不存在")
                thread = owned(session, owner, row.thread_id)
                answer = json.loads(self.box.decrypt(turn.payload))["answer"]
                answer.update(conversation_id=row.thread_id, can_follow=resumable(thread))
                result["answer"] = answer
            elif row.status == "failed":
                result.update(error=row.error, message=ERRORS.get(row.error, "问答未完成，请重试"))
            elif row.preview:
                result["preview"] = (decrypt_preview or self.box.decrypt)(row.preview).decode()
            return result

    def stop(self, owner, run_id):
        with self.db.session.begin() as session:
            row = session.scalar(
                select(AskRun).where(AskRun.user_id == owner, AskRun.id == run_id).with_for_update()
            )
            if not row:
                raise HTTPException(404, "问答不存在")
            if row.status in ACTIVE:
                row.status, row.preview = "cancelled", None
            return row.status

    def claim(self, limit):
        with self.db.session.begin() as session:
            # Share the upstream allowance even when multiple worker processes run.
            if not session.scalar(text("SELECT pg_try_advisory_xact_lock(48131643)")):
                return []
            active = session.scalar(
                select(func.count()).select_from(AskRun).where(AskRun.status == "running")
            )
            limit = min(limit, 12 - active)
            if limit <= 0:
                return []
            rows = session.scalars(
                select(AskRun)
                .where(AskRun.status == "queued", AskRun.created_at > now() - MAX_AGE)
                .order_by(AskRun.created_at)
                .limit(limit)
                .with_for_update(skip_locked=True)
            ).all()
            for row in rows:
                row.status = "running"
            return rows

    def maintain(self):
        with self.db.session.begin() as session:
            # An interrupted stream cannot be replayed safely without a new user action.
            session.execute(
                update(AskRun)
                .where(AskRun.status.in_(ACTIVE), AskRun.created_at <= now() - MAX_AGE)
                .values(status="failed", error=504, preview=None)
            )
            session.execute(delete(AskRun).where(AskRun.created_at < now() - timedelta(days=7)))

    def checkpoint(self, run_id, preview=None, error=None):
        with self.db.session.begin() as session:
            if not error and not preview:
                return session.scalar(select(AskRun.status).where(AskRun.id == run_id)) == "running"
            # A concurrent stop must win over both a late preview and a worker error.
            change = update(AskRun).where(AskRun.id == run_id, AskRun.status == "running")
            if error:
                change = change.values(status="failed", error=error, preview=None)
            else:
                change = change.values(preview=self.box.encrypt(preview.encode()))
            return session.execute(change).rowcount == 1


async def execute(runs, settings, row):
    from .hosted_upstream import ASK_TIMEOUT, ask, stored_affiliations, upstream_client

    owner, thread = row.user_id, row.thread_id
    version = follow = None
    status = 502
    preview = saved = ""

    async def emit(frame):
        nonlocal preview
        if frame["kind"] == "delta":
            preview = (preview + frame["text"])[:64000]

    try:
        question, user_profile = _question_parts(runs.box.decrypt(row.question))
        affiliations = await asyncio.to_thread(stored_affiliations, runs.db, owner)
        if thread:
            follow, version = await asyncio.to_thread(runs.reserve, owner, thread, ASK_TIMEOUT + 30)
        async with upstream_client(settings, owner) as client:
            if not await asyncio.to_thread(runs.checkpoint, row.id):
                return
            task = asyncio.create_task(ask(client, owner, question, follow, emit, affiliations, user_profile))
            try:
                async with asyncio.timeout(ASK_TIMEOUT):
                    while not task.done():
                        await asyncio.wait({task}, timeout=0.6)
                        if task.done():
                            break
                        snapshot = preview
                        if not await asyncio.to_thread(
                            runs.checkpoint, row.id, snapshot if snapshot != saved else None
                        ):
                            return
                        saved = snapshot
                    raw = dict(await task)
            finally:
                if not task.done():
                    task.cancel()
                await asyncio.gather(task, return_exceptions=True)
        token = raw.pop("follow_token", None)
        if token is not None and not isinstance(token, str):
            raise ValueError("Invalid follow token")
        await asyncio.to_thread(runs.save, owner, thread, version, question, raw, token, run_id=row.id)
        version = None
        status = None
    except HTTPException as exc:
        status = exc.status_code
    except (TimeoutError, httpx.TimeoutException):
        status = 504
    except Exception as exc:
        log.warning("ask_run_failed id=%s error=%s", row.id, type(exc).__name__)
    finally:
        if version is not None:
            await asyncio.to_thread(runs.release, owner, thread, version, status == 410)
        if status:
            await asyncio.to_thread(runs.checkpoint, row.id, error=status)


async def run_queue(db, settings):
    runs = Runs(db, settings)
    tasks = set()
    next_cleanup = 0
    try:
        while True:
            try:
                if time.monotonic() >= next_cleanup:
                    await asyncio.to_thread(runs.maintain)
                    next_cleanup = time.monotonic() + 60
                for task in list(tasks):
                    if task.done():
                        tasks.remove(task)
                        task.result()
                if len(tasks) < 12:
                    for row in await asyncio.to_thread(runs.claim, 12 - len(tasks)):
                        tasks.add(asyncio.create_task(execute(runs, settings, row)))
            except Exception as exc:
                log.warning("ask_queue_unavailable error=%s", type(exc).__name__)
                await asyncio.sleep(3)
            await asyncio.sleep(0.5)
    finally:
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
