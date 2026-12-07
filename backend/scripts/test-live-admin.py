"""Check the running admin console and actual model, leaving one reviewable draft."""

import json
import time
from pathlib import Path

import httpx
from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parents[1]
BASE = "http://127.0.0.1:18765"


def main():
    lines = (ROOT / ".local-admin-access.txt").read_text("utf-8").splitlines()
    username = next(line.removeprefix("用户名 ") for line in lines if line.startswith("用户名 "))
    password = next(line.removeprefix("密码 ") for line in lines if line.startswith("密码 "))
    with httpx.Client(base_url=BASE, timeout=30) as client:
        response = client.post("/api/v1/admin/auth/login", json={"username": username, "password": password})
        response.raise_for_status()
        headers = {"Authorization": "Bearer " + response.json()["data"]["access_token"]}
        overview = client.get("/api/v1/admin/overview", headers=headers).json()["data"]
        assert overview["llm_mode"] == "openai", "This test requires the configured actual model"
        response = client.post(
            "/api/v1/admin/presets/regulatory-daily/runs",
            headers={**headers, "Idempotency-Key": "admin-console-acceptance-20261207"},
        )
        response.raise_for_status()
        job_id = response.json()["data"]["job_id"]
        original = client.get("/api/v1/admin/jobs/" + job_id, headers=headers).json()["data"]
        if original["status"] == "failed":
            # Exercise the admin retry action while preserving the original failure.
            response = client.post(
                "/api/v1/admin/jobs/" + job_id + "/retry",
                headers={**headers, "Idempotency-Key": "admin-console-concise-retry-20261207"},
            )
            response.raise_for_status()
            job_id = response.json()["data"]["job_id"]
        last = None
        deadline = time.monotonic() + 600
        while time.monotonic() < deadline:
            job = client.get("/api/v1/admin/jobs/" + job_id, headers=headers).json()["data"]
            if job["status"] != last:
                print(json.dumps({"job_id": job_id, "status": job["status"]}), flush=True)
                last = job["status"]
            if job["status"] in {"succeeded", "failed"}:
                break
            time.sleep(2)
        assert job["status"] == "succeeded", {
            k: job.get(k) for k in ("status", "error_code", "error_message")
        }
        content = client.get("/api/v1/admin/contents/" + job["result_id"], headers=headers).json()["data"]
        assert content["status"] == "draft" and content["citations"]
        assert content["coverage"]["review"]["supported"]
        assert content["is_demo"], "Current MCP test source must be marked synthetic"
        errors = []
        with sync_playwright() as p:
            browser = p.chromium.launch(channel="msedge", headless=True)
            page = browser.new_page(viewport={"width": 1440, "height": 1024})
            page.on("pageerror", lambda error: errors.append(str(error)))
            page.goto(BASE + "/admin/")
            page.get_by_label("管理员账号", exact=True).fill(username)
            page.get_by_label("密码", exact=True).fill(password)
            page.get_by_role("button", name="进入工作台").click()
            expect(page.locator(".metrics")).to_be_visible(timeout=15000)
            page.screenshot(path=str(ROOT / "artifacts/admin-live-overview.png"), full_page=True)
            page.get_by_role("link", name="内容审核", exact=True).click()
            page.get_by_role("row").filter(has_text=content["title"]).get_by_role(
                "button", name="查看与审核"
            ).click()
            expect(page.get_by_role("dialog")).to_contain_text(content["title"])
            expect(page.get_by_role("dialog").get_by_role("button", name="审核并发布")).to_be_visible()
            page.screenshot(path=str(ROOT / "artifacts/admin-live-draft.png"), full_page=True)
            assert not errors, errors
            browser.close()
        result = {
            "passed": True,
            "model": overview["model"],
            "mcp_mode": overview["mcp_mode"],
            "job_id": job_id,
            "content_id": content["id"],
            "status": "draft",
            "review_supported": True,
            "citations": len(content["citations"]),
            "javascript_errors": errors,
        }
        (ROOT / "artifacts/admin-live.json").write_text(
            json.dumps(result, ensure_ascii=False, indent=2), "utf-8"
        )
        print(json.dumps(result, ensure_ascii=False))


if __name__ == "__main__":
    main()
