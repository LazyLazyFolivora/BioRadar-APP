from __future__ import annotations

import argparse
import asyncio
import contextlib
import json
import logging
import secrets
import subprocess
import sys
import time

from .config import ROOT


def init_local():
    from .auth import password_hash

    destination = ROOT / ".env"
    if destination.exists():
        raise SystemExit(".env already exists; left untouched")
    password = secrets.token_urlsafe(12)
    template = (ROOT / ".env.example").read_text("utf-8")
    template = template.replace(
        "replace-with-a-random-secret-of-at-least-32-characters", secrets.token_urlsafe(48)
    )
    users = {"demo": {"user_id": "local-demo", "password_hash": password_hash(password)}}
    template = template.replace("RADAR_AUTH_USERS={}", "RADAR_AUTH_USERS='" + json.dumps(users) + "'")
    destination.write_text(template, "utf-8")
    (ROOT / ".local-access.txt").write_text(
        f"仅用于本机开发\nAPI http://127.0.0.1:18765\n安卓模拟器 http://10.0.2.2:18765\n"
        f"用户名 demo\n密码 {password}\n",
        "utf-8",
    )
    print("Created .env and .local-access.txt. Existing databases were not modified.")


async def worker(jobs, pipeline, topics, *, once: bool, schedule: bool):
    from .errors import PipelineError
    from .jobs import run_one
    from .sync import sync_configured_feed
    from .workers import HEARTBEAT_INTERVAL_SECONDS, TRANSIENT_DATABASE_ERRORS, WorkerHealth

    logger = logging.getLogger(__name__)
    health = WorkerHealth(jobs.db)

    async def heartbeat():
        while True:
            try:
                await asyncio.to_thread(health.touch)
            except TRANSIENT_DATABASE_ERRORS as exc:
                logger.warning("Worker heartbeat database unavailable (%s)", type(exc).__name__)
            await asyncio.sleep(HEARTBEAT_INTERVAL_SECONDS)

    async def consume():
        delay = 1
        while True:
            try:
                ran = await run_one(jobs, pipeline)
                if once:
                    return
                if not ran:
                    effective = await asyncio.to_thread(jobs.config.effective, jobs.db)
                    await asyncio.sleep(effective.policy.worker_poll_seconds)
                delay = 1
            except TRANSIENT_DATABASE_ERRORS as exc:
                if once:
                    raise
                logger.warning("Worker database unavailable (%s); retrying in %ss", type(exc).__name__, delay)
                await asyncio.sleep(delay)
                delay = min(delay * 2, 30)

    async def schedule_loop():
        from fastapi import HTTPException

        while True:
            try:
                await asyncio.to_thread(topics.schedule)
            except TRANSIENT_DATABASE_ERRORS as exc:
                logger.warning("Scheduler database unavailable (%s)", type(exc).__name__)
            except (HTTPException, ValueError) as exc:
                logger.warning("Scheduler submission rejected (%s); retrying next tick", type(exc).__name__)
            await asyncio.sleep(30)

    async def notifications_loop():
        from .documents import dispatch_notifications
        while True:
            try:
                ran = await asyncio.to_thread(dispatch_notifications, jobs.db)
            except TRANSIENT_DATABASE_ERRORS as exc:
                logger.warning("Notification database unavailable (%s)", type(exc).__name__)
                ran = False
            await asyncio.sleep(0.1 if ran else 2)

    async def calendar_loop():
        from .calendar import send_due_notices, sync_calendar

        while True:
            try:
                while await asyncio.to_thread(send_due_notices, jobs.db, jobs.config.settings) == 500:
                    await asyncio.sleep(0.2)
                await sync_calendar(jobs.db, jobs.config)
            except TRANSIENT_DATABASE_ERRORS as exc:
                logger.warning("Calendar sync database unavailable (%s)", type(exc).__name__)
            await asyncio.sleep(60)

    async def sync_feed():
        settings = jobs.config.settings
        while True:
            delay = settings.upstream_sync_interval_seconds
            try:
                effective = await asyncio.to_thread(jobs.config.effective, jobs.db)
                if effective.settings.mcp_mode == "http":
                    async with asyncio.timeout(45):
                        result = await sync_configured_feed(jobs.db, effective.settings, settings.upstream_consumer_id)
                    if result["inserted"]:
                        logger.info(
                            "upstream_sync inserted=%s invalidated=%s acknowledged=%s",
                            result["inserted"], result["invalidated"], result["acked_seq"],
                        )
                    if result["has_more"] and not result["is_preview"] and result["inserted"]:
                        delay = 1
            except PipelineError as exc:
                logger.warning("upstream_sync_failed code=%s", exc.code)
            except (TimeoutError, OSError, ExceptionGroup, *TRANSIENT_DATABASE_ERRORS) as exc:
                logger.warning("upstream_sync_failed error_type=%s", type(exc).__name__)
            await asyncio.sleep(delay)

    pulse = asyncio.create_task(heartbeat())
    settings = jobs.config.settings
    concurrency = settings.worker_concurrency if settings.redis_coordination_url and not once else 1
    if once and schedule:
        await asyncio.to_thread(topics.schedule)
    tasks = [pulse, *[asyncio.create_task(consume()) for _ in range(concurrency)]]
    if not once:
        tasks.append(asyncio.create_task(notifications_loop()))
        if settings.app_service_token.get_secret_value():
            from .ask_runs import run_queue
            tasks.append(asyncio.create_task(run_queue(jobs.db, settings)))
    if schedule and not once:
        tasks.append(asyncio.create_task(schedule_loop()))
        tasks.append(asyncio.create_task(calendar_loop()))
        if settings.upstream_consumer_id or settings.editorial_consumer:
            from .card_feedback import feedback_loop
            tasks.append(asyncio.create_task(feedback_loop(jobs)))
        if settings.editorial_consumer:
            from .production import production_loop
            tasks.append(asyncio.create_task(production_loop(jobs)))
    if not once and jobs.config.settings.upstream_consumer_id:
        tasks.append(asyncio.create_task(sync_feed()))
    try:
        completed, _ = await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
        # Unexpected heartbeat failure must not leave a consumer reporting false health.
        for task in completed:
            await task
    finally:
        for task in tasks:
            task.cancel()
            with contextlib.suppress(asyncio.CancelledError, Exception):
                await task
        with contextlib.suppress(*TRANSIENT_DATABASE_ERRORS):
            await asyncio.to_thread(health.remove)


def supervise_worker(*, schedule: bool):
    """Local process supervisor; taskkill /T on the parent stops its child too."""
    command = [sys.executable, "-m", "radar_backend.cli", "worker"]
    if schedule:
        command.append("--schedule")
    delay = 1
    while True:
        started = time.monotonic()
        result = subprocess.run(command, cwd=ROOT, check=False)
        if result.returncode == 0:
            return
        if time.monotonic() - started > 60:
            delay = 1
        logging.getLogger(__name__).error("Worker exited (%s); restarting in %ss", result.returncode, delay)
        time.sleep(delay)
        delay = min(delay * 2, 30)


async def smoke_model(settings):
    from .llm import Model

    model = Model(settings)
    tool = {
        "type": "function",
        "function": {
            "name": "echo_probe",
            "description": "返回给定测试文本",
            "parameters": {
                "type": "object",
                "properties": {"text": {"type": "string"}},
                "required": ["text"],
                "additionalProperties": False,
            },
        },
    }
    messages = [{"role": "user", "content": "请调用 echo_probe，参数 text 是 radar-smoke。不要直接回答。"}]
    reply = await model.complete(messages, tools=[tool])
    calls = reply.get("tool_calls")
    if not calls or calls[0]["function"]["name"] != "echo_probe":
        raise RuntimeError("Model did not call the probe tool")
    messages.append({"role": "assistant", "content": reply.get("content"), "tool_calls": calls})
    for call in calls:
        messages.append({"role": "tool", "tool_call_id": call["id"], "content": '{"text":"radar-smoke"}'})
    final = await model.complete(messages)
    count, mode = await model.token_count(messages, [tool])
    structured = await model.json(
        "返回 ok=true",
        {},
        {
            "type": "object",
            "required": ["ok"],
            "properties": {"ok": {"type": "boolean"}},
            "additionalProperties": False,
        },
    )
    print(
        json.dumps(
            {
                "model": settings.llm_model,
                "tool_call": calls[0]["function"]["name"],
                "tool_roundtrip": bool(final.get("content")),
                "structured_output": structured,
                "tokenizer": mode,
                "input_tokens": count,
                "usage": model.usage,
            },
            ensure_ascii=False,
            indent=2,
        )
    )


def main():
    parser = argparse.ArgumentParser(description="BioRadar App backend operator commands")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("init-local")
    sub.add_parser("migrate")
    sub.add_parser("import-presets")
    sub.add_parser("export-openapi")
    sub.add_parser("smoke-model")
    sync = sub.add_parser("sync-upstream")
    sync.add_argument("--consumer-id", required=True)
    sync.add_argument("--limit", type=int, default=20)
    admin_parser = sub.add_parser("create-admin")
    admin_parser.add_argument("--username", default="admin")
    sub.add_parser("enqueue-presets").add_argument("--include-disabled", action="store_true")
    work = sub.add_parser("worker")
    work.add_argument("--once", action="store_true")
    work.add_argument("--schedule", action="store_true")
    sub.add_parser("supervise-worker").add_argument("--schedule", action="store_true")
    serve = sub.add_parser("serve")
    serve.add_argument("--host", default=None)
    serve.add_argument("--port", type=int, default=None)
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    if args.command == "init-local":
        init_local()
        return
    if args.command == "supervise-worker":
        supervise_worker(schedule=args.schedule)
        return
    from .config import Configuration, Settings

    settings = Settings()
    if args.command == "serve":
        import uvicorn

        uvicorn.run(
            "radar_backend.api:create_app",
            factory=True,
            workers=1,
            host=args.host or settings.api_host,
            port=args.port if args.port is not None else settings.api_port,
            limit_concurrency=settings.api_limit_concurrency,
            timeout_keep_alive=settings.api_timeout_keep_alive_seconds,
        )
        return
    if args.command == "migrate":
        from alembic import command
        from alembic.config import Config

        command.upgrade(Config(str(ROOT / "alembic.ini")), "head")
        return
    if args.command == "smoke-model":
        asyncio.run(smoke_model(settings))
        return
    if args.command == "export-openapi":
        from .api import create_app

        app = create_app(settings)
        (ROOT / "openapi.json").write_text(json.dumps(app.openapi(), ensure_ascii=False, indent=2), "utf-8")
        app.state.db.close()
        print("Exported openapi.json")
        return
    from .generation import Pipeline
    from .jobs import Jobs
    from .services import TopicService
    from .storage import Database

    config = Configuration(settings)
    db = Database.from_settings(settings, role="worker" if args.command == "worker" else None)
    jobs = Jobs(db, config)
    topics = TopicService(db, config, jobs)
    try:
        if args.command == "create-admin":
            from sqlalchemy import select

            from .auth import password_hash
            from .storage import AdminAudit, Administrator

            if not 1 <= len(args.username) <= 80 or not args.username.strip():
                raise SystemExit("Username must be 1–80 characters")
            password = secrets.token_urlsafe(18)
            with db.session.begin() as session:
                if session.scalar(select(Administrator.id).where(Administrator.username == args.username)):
                    raise SystemExit("Administrator already exists; no credentials were changed")
                account = Administrator(username=args.username, password_hash=password_hash(password))
                session.add(account)
                session.flush()
                session.add(AdminAudit(actor="local-cli", action="auth.create", object_id=account.id))
            (ROOT / ".local-admin-access.txt").write_text(
                f"仅供本机管理员使用，请勿提交或分享此文件\n"
                f"后台 http://127.0.0.1:18765/admin/\n用户名 {args.username}\n密码 {password}\n"
                "可在后台更改密码，更改后此文件中的密码失效。\n",
                "utf-8",
            )
            print("Administrator created. Credentials saved to .local-admin-access.txt.")
        elif args.command == "sync-upstream":
            from .sync import sync_configured_feed

            async def pull():
                effective = config.effective(db).settings
                if effective.mcp_mode != "http":
                    raise SystemExit("sync-upstream requires real MCP configuration")
                return await sync_configured_feed(db, effective, args.consumer_id, args.limit)

            print(json.dumps(asyncio.run(pull()), ensure_ascii=False, indent=2))
        elif args.command == "import-presets":
            print(
                f"Imported {topics.import_presets()} platform topic definitions; no business facts inserted."
            )
        elif args.command == "enqueue-presets":
            topics.import_presets()
            print(json.dumps(topics.schedule(force=args.include_disabled)))
        elif args.command == "worker":
            topics.import_presets()
            asyncio.run(worker(jobs, Pipeline(settings, db), topics, once=args.once, schedule=args.schedule))
    finally:
        db.close()


if __name__ == "__main__":
    main()
