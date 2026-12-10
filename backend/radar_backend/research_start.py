"""One durable submission for the reader: define, schedule optionally, and generate."""
from copy import deepcopy
from datetime import timedelta

from fastapi import HTTPException
from sqlalchemy import select, text

from .runtime_config import configuration_snapshot
from .storage import GenerationJob, Topic, now
from .topic_schedule import next_slot
from .upstream import digest


def start_research(db, config, jobs, owner, payload):
    request = payload.model_dump(mode="json")
    fingerprint = digest(request)
    key = "start:" + str(payload.request_id)
    with configuration_snapshot(config, db) as (effective, session):
        session.execute(text("SELECT pg_advisory_xact_lock(hashtextextended(:key, 0))"), {"key": f"user:{owner}"})
        previous = session.scalar(select(GenerationJob).where(
            GenerationJob.idempotency_scope == f"user:{owner}:{payload.kind}", GenerationJob.idempotency_key == key))
        if previous:
            if previous.input_json.get("start_request_hash") != fingerprint:
                raise HTTPException(409, "这次提交的内容已经改变，请重新提交")
            return previous
        recipe = {}
        if payload.template_id:
            template = session.scalar(select(Topic).where(Topic.id == str(payload.template_id),
                Topic.source == "platform", Topic.status == "active", Topic.kind == payload.kind))
            if not template:
                raise HTTPException(404, "参考主题不存在或已停止推荐")
            recipe = deepcopy(template.recipe_json)
        objective = payload.prompt
        if payload.additional_requirements.strip():
            objective += "\n\n补充要求：\n" + payload.additional_requirements.strip()
        recipe.update(objective=objective, scope=payload.scope, questions=[objective],
                      additional_requirements=payload.additional_requirements.strip())
        if payload.kind == "topic_report":
            recipe["plan_on_run"] = True
        skill_id = recipe.get("skill_id")
        if skill_id and skill_id not in effective.skills:
            raise HTTPException(409, "该主题的研究方法暂不可用，请重新选择主题")
        stamp = now()
        automatic = bool(payload.schedule and payload.schedule.enabled)
        topic = None
        if payload.kind == "topic_report" or automatic:
            schedule = {}
            if automatic:
                schedule = {**payload.schedule.model_dump(), "timezone":"Asia/Shanghai", "revision":1,
                            "next_run_at":next_slot(payload.schedule, stamp).isoformat(), "last_status":"scheduled"}
            title = payload.title.strip() or " ".join(payload.prompt.split())[:28]
            topic = Topic(source="user", owner_user_id=owner, kind=payload.kind, title=title,
                          prompt=payload.prompt, scope_json=payload.scope, recipe_json=recipe,
                          lookback_days=payload.lookback_days, schedule_config=schedule)
            session.add(topic)
            session.flush()
        window = payload.date_range.window() if payload.date_range else None
        if window is None and (payload.kind == "brief" or automatic):
            window = {"start":(stamp-timedelta(days=payload.lookback_days)).isoformat(),"end":stamp.isoformat()}
        if topic and payload.kind == "topic_report":
            topic.recipe_json = {**recipe, "research_window": window}
        job = jobs.submit(kind=payload.kind, owner=owner, key=key, prompt=objective, scope=payload.scope,
                          topic_id=topic.id if topic else None, recipe=recipe, skill_id=skill_id, window=window,
                          _session=session, _config=effective)
        job.input_json = {**job.input_json, "start_request_hash":fingerprint}
        return job
