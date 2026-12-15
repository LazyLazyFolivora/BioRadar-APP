"""Read-only credential check: no ACK, generation or feedback."""

import asyncio

from .config import Configuration, Settings
from .hosted_upstream import json_call
from .storage import Database
from .sync import cursor_state, http_updates, upstream_namespace


async def main():
    settings = Settings()
    db = Database.from_settings(settings)
    try:
        cfg = Configuration(settings).effective(db).settings
        consumer = cfg.upstream_consumer_id or cfg.editorial_consumer
        if consumer:
            seq, _ = cursor_state(db, upstream_namespace(cfg), consumer)
            try:
                page = await http_updates(cfg, consumer_id=consumer, since_seq=seq, limit=1)
                valid = page.get("consumer_id") == consumer and isinstance(page.get("cards"), list)
                print(
                    "student:",
                    "OK" if valid else "invalid response",
                    "dedicated" if cfg.mcp_student_token.get_secret_value() else "legacy header",
                )
            except Exception as exc:
                print(
                    "student:",
                    getattr(getattr(exc.__cause__, "response", None), "status_code", "unavailable"),
                )
        else:
            print("student: consumer not configured")
        if not settings.app_service_token.get_secret_value():
            print("hosted: not configured")
            return
        try:
            result = await json_call(
                settings, "bioradar_healthcheck", "GET", "/api/v1/upstream/custom-topics"
            )
            print("hosted:", "OK" if isinstance(result.get("items"), list) else "invalid response")
        except Exception as exc:
            print("hosted:", getattr(exc, "status_code", "unavailable"))
    finally:
        db.close()


if __name__ == "__main__":
    asyncio.run(main())
