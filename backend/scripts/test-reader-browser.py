"""Read-only browser acceptance against the running backend's real article data."""

import json
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parents[1]


def main():
    lines = (ROOT / ".local-access.txt").read_text("utf-8").splitlines()
    account = {
        "username": next(line.removeprefix("用户名 ") for line in lines if line.startswith("用户名 ")),
        "password": next(line.removeprefix("密码 ") for line in lines if line.startswith("密码 ")),
    }
    state = json.loads((ROOT / "artifacts/reader-editorial-acceptance.json").read_text("utf-8"))
    errors, results = [], []
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(channel="msedge", headless=True)
        page = browser.new_page(viewport={"width": 430, "height": 932}, reduced_motion="reduce")
        page.on("pageerror", lambda error: errors.append(str(error)))
        page.goto("http://127.0.0.1:18765/app/")
        connected = page.evaluate(
            """async account => {
            mobileApi.disconnect(); openSettings();
            document.querySelector('#apiAddress').value='http://127.0.0.1:18765';
            document.querySelector('#username').value=account.username;
            document.querySelector('#password').value=account.password;
            await connectApi({preventDefault(){}}); return mobileApi.connected;
        }""",
            account,
        )
        assert connected
        for kind in ("brief", "report"):
            content_id = state.get("display_brief_id") if kind == "brief" else state["report_id"]
            assert content_id, f"No readable {kind} sample"
            page.evaluate(
                "async ({id,report})=>openGeneratedArticle(id,report)",
                {"id": content_id, "report": kind == "report"},
            )
            body = page.locator("#contentBody .reader-article")
            expect(body).to_be_visible()
            expect(body.locator(".article-section .pill")).to_have_count(0)
            assert body.locator(".content-paragraph").count() >= 2
            sources = body.locator(".content-citation")
            assert sources.count() > 0
            for source in sources.all():
                source.locator("summary").click()
            text = body.inner_text()
            for token in (
                "snapshot:",
                "has_results",
                "MCP ·",
                "version_id",
                '"source_id"',
                "原件版本",
                "卡片版本",
            ):
                assert token not in text, token
            urls = body.locator(".article-source-link").evaluate_all("els=>els.map(e=>e.href)")
            assert len(urls) == len(set(urls)), "Duplicate references to the same public document"
            page.locator("#contentBody h2").scroll_into_view_if_needed()
            page.screenshot(path=str(ROOT / f"artifacts/reader-{kind}-browser.png"), full_page=True)
            results.append(
                {
                    "kind": kind,
                    "content_id": content_id,
                    "title": body.locator("h2").inner_text(),
                    "paragraphs": body.locator(".content-paragraph").count(),
                    "references": sources.count(),
                    "public_source_links": len(urls),
                }
            )
        assert not errors, errors
        (ROOT / "artifacts/reader-browser-acceptance.json").write_text(
            json.dumps(
                {"passed": True, "results": results, "js_errors": errors}, ensure_ascii=False, indent=2
            ),
            "utf-8",
        )
        print(json.dumps(results, ensure_ascii=False))
        browser.close()


if __name__ == "__main__":
    main()
