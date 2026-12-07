"""Real Edge browser E2E on a temporary PostgreSQL schema; production data is untouched."""

import asyncio
import json
import secrets
import threading
import time
from pathlib import Path

import httpx
import uvicorn
from playwright.sync_api import expect, sync_playwright
from sqlalchemy import event, text

from radar_backend.api import create_app
from radar_backend.auth import password_hash
from radar_backend.config import Settings
from radar_backend.generation import Pipeline
from radar_backend.jobs import run_one
from radar_backend.services import TopicService
from radar_backend.storage import Administrator, Base, Database
from radar_backend.workers import WorkerHealth

ROOT = Path(__file__).resolve().parents[1]
BASE = "http://127.0.0.1:18766"


def main():
    schema = "browser_" + secrets.token_hex(8)
    password = secrets.token_urlsafe(18)
    settings = Settings(
        environment="test",
        auth_secret=secrets.token_urlsafe(40),
        mcp_mode="fixture",
        llm_mode="fixture",
        auth_users={"reader": {"user_id": "browser-reader", "password_hash": password_hash(password)}},
    )
    database = Database(settings.database_url)
    with database.engine.begin() as conn:
        conn.execute(text(f'CREATE SCHEMA "{schema}"'))
    db = Database(settings.database_url)

    @event.listens_for(db.engine, "connect")
    def set_schema(connection, record):
        previous = connection.autocommit
        connection.autocommit = True
        with connection.cursor() as cursor:
            cursor.execute(f'SET search_path TO "{schema}"')
        connection.autocommit = previous

    stop = threading.Event()
    server = None
    worker_thread = None
    server_thread = None
    errors = []
    try:
        Base.metadata.create_all(db.engine)
        with db.session.begin() as session:
            session.add(Administrator(username="operator", password_hash=password_hash(password)))
        app = create_app(settings, database=db)
        jobs, config = app.state.jobs, app.state.config
        TopicService(db, config, jobs).import_presets()
        pipeline = Pipeline(settings, db)
        server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=18766, log_level="error"))
        server_thread = threading.Thread(target=server.run, daemon=True)
        server_thread.start()

        async def worker():
            health = WorkerHealth(db)
            try:
                while not stop.is_set():
                    await asyncio.to_thread(health.touch)
                    if not await run_one(jobs, pipeline):
                        await asyncio.sleep(0.1)
            finally:
                await asyncio.to_thread(health.remove)

        worker_thread = threading.Thread(target=lambda: asyncio.run(worker()), daemon=True)
        worker_thread.start()
        for _ in range(100):
            if server.started:
                break
            time.sleep(0.05)
        assert server.started, "Isolated test server did not start"
        artifacts = ROOT / "artifacts"
        artifacts.mkdir(exist_ok=True)
        with httpx.Client(base_url=BASE) as client, sync_playwright() as playwright:
            reader = client.post(
                "/api/v1/mobile/auth/login", json={"username": "reader", "password": password}
            ).json()["data"]["token"]
            mobile = {"Authorization": "Bearer " + reader}
            browser = playwright.chromium.launch(channel="msedge", headless=True)
            page = browser.new_page(viewport={"width": 1440, "height": 1024}, reduced_motion="reduce")
            page.on("pageerror", lambda error: errors.append(str(error)))
            page.on(
                "console", lambda message: errors.append(message.text) if message.type == "error" else None
            )
            page.goto(BASE + "/admin/")
            page.screenshot(path=str(artifacts / "admin-login.png"))
            page.get_by_label("管理员账号", exact=True).fill("operator")
            page.get_by_label("密码", exact=True).fill(password)
            page.get_by_role("button", name="进入工作台").click()
            try:
                expect(page.locator(".metrics")).to_be_visible(timeout=15000)
            except Exception:
                print(
                    json.dumps(
                        {"js_errors": errors, "login_error": page.locator("#login-error").inner_text()},
                        ensure_ascii=False,
                    )
                )
                page.screenshot(path=str(artifacts / "admin-browser-failure.png"))
                raise
            page.get_by_role("link", name="快讯与专题", exact=True).click()
            expect(page.locator(".rule-card")).to_have_count(2)
            page.get_by_role("button", name="新建研究规则").click()
            dialog = page.get_by_role("dialog")
            dialog.get_by_label("规则编号", exact=False).fill("browser-regulatory")
            dialog.get_by_label("名称", exact=True).fill("监管变化每日观察")
            dialog.get_by_label("研究问题", exact=True).fill(
                "跟踪演示项目最新监管变化，核对原件证据，明确哪些变化值得继续关注。"
            )
            dialog.get_by_label("研究方法 / Skill").select_option("regulatory")
            dialog.get_by_role("button", name="保存规则", exact=True).click()
            expect(dialog).not_to_be_visible()
            expect(page.locator(".rule-card")).to_have_count(3)
            page.screenshot(path=str(artifacts / "admin-rules.png"), full_page=True)
            card = page.locator(".rule-card").filter(has=page.get_by_role("heading", name="监管变化每日观察"))
            card.get_by_role("button", name="生成一篇").click()
            expect(dialog).to_be_visible()
            for _ in range(25):
                if dialog.get_by_role("button", name="预览成稿").count():
                    break
                time.sleep(0.2)
                dialog.get_by_role("button", name="刷新状态").click()
            expect(dialog.get_by_role("button", name="预览成稿")).to_be_visible()
            assert client.get("/api/v1/mobile/feed", headers=mobile).json()["data"]["items"] == []
            dialog.get_by_role("button", name="预览成稿").click()
            expect(dialog.get_by_role("button", name="审核并发布")).to_be_visible()
            page.screenshot(path=str(artifacts / "admin-review.png"), full_page=True)
            dialog.get_by_role("button", name="审核并发布").click()
            dialog.get_by_label("审核说明", exact=False).fill("浏览器验收：核对演示证据后发布")
            dialog.get_by_role("button", name="发布内容", exact=True).click()
            expect(dialog).not_to_be_visible()
            feed = client.get("/api/v1/mobile/feed", headers=mobile).json()["data"]["items"]
            assert len(feed) == 1 and feed[0]["is_demo"]
            article_id = feed[0]["id"]
            page.get_by_role("link", name="内容审核", exact=True).click()
            expect(page.get_by_role("button", name="查看与审核")).to_be_visible()
            page.get_by_role("button", name="查看与审核").click()
            dialog.get_by_role("button", name="下架内容", exact=True).click()
            dialog.get_by_label("审核说明", exact=False).fill("浏览器验收完成")
            dialog.get_by_role("button", name="下架内容", exact=True).click()
            expect(dialog).not_to_be_visible()
            assert client.get("/api/v1/mobile/articles/" + article_id, headers=mobile).status_code == 404

            page.get_by_role("link", name="编排 Skills", exact=True).click()
            expect(page.locator(".skill-grid .rule-card")).to_have_count(4)
            page.locator(".skill-grid .rule-card").first.get_by_role("button", name="查看与编辑").click()
            dialog.get_by_label("版本号").fill("browser-v2")
            dialog.get_by_label("必答研究问题").fill("有哪些新的证据？\n结论可能被什么推翻？")
            dialog.get_by_role("button", name="保存 Skill", exact=True).click()
            expect(dialog).not_to_be_visible()
            expect(page.locator(".skill-grid")).to_contain_text("browser-v2")

            page.get_by_role("link", name="系统配置", exact=True).click()
            expect(page.get_by_label("推荐时间范围（天）")).to_be_visible()
            page.get_by_label("推荐时间范围（天）").fill("45")
            page.get_by_role("button", name="保存系统配置").click()
            expect(page.get_by_label("推荐时间范围（天）")).to_have_value("45")
            expect(page.locator("#toast")).to_contain_text("系统配置已保存")
            page.get_by_role("link", name="操作记录", exact=True).click()
            expect(page.locator("tbody")).to_contain_text("下架内容")
            page.get_by_role("link", name="生成任务", exact=True).click()
            expect(page.locator("tbody")).to_contain_text("已完成")
            page.get_by_role("button", name="查看过程").click()
            expect(dialog.locator(".trace")).to_have_count(3)
            dialog.get_by_label("关闭弹窗").click()

            page.get_by_role("link", name="工作概览", exact=True).click()
            expect(page.locator(".metrics")).to_be_visible()
            page.screenshot(path=str(artifacts / "admin-overview.png"), full_page=True)
            page.reload()
            expect(page.locator(".metrics")).to_be_visible()
            page.set_viewport_size({"width": 390, "height": 844})
            page.screenshot(path=str(artifacts / "admin-mobile.png"), full_page=True)
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth"), (
                "Page overflows mobile viewport"
            )
            page.set_viewport_size({"width": 1440, "height": 1024})
            page.get_by_role("button", name="退出登录", exact=True).click()
            expect(page.get_by_role("button", name="进入工作台")).to_be_visible()
            assert not errors, errors
            browser.close()
        result = {
            "passed": True,
            "flows": [
                "login",
                "create_rule",
                "run",
                "review",
                "publish",
                "mobile_feed",
                "withdraw",
                "skills",
                "settings",
                "trace",
                "audit",
                "reload",
                "responsive",
                "logout",
            ],
            "javascript_errors": errors,
            "database": "temporary schema, removed",
        }
        (ROOT / "artifacts/admin-browser.json").write_text(
            json.dumps(result, ensure_ascii=False, indent=2), "utf-8"
        )
        print(json.dumps(result, ensure_ascii=False))
    finally:
        stop.set()
        if worker_thread:
            worker_thread.join(10)
        if server:
            server.should_exit = True
        if server_thread:
            server_thread.join(10)
        db.close()
        assert schema.startswith("browser_") and len(schema) == 24
        with database.engine.begin() as conn:
            conn.execute(text(f'DROP SCHEMA "{schema}" CASCADE'))
        database.close()


if __name__ == "__main__":
    main()
