"""Exercise the current Android assets against the running backend and actual model.

Uses a local development account. MCP fixtures are explicitly synthetic. No
production data is touched. Completed reports remain available for inspection.
"""

import json
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parents[1]


def main():
    lines = (ROOT / ".local-access.txt").read_text("utf-8").splitlines()
    password = next(line.removeprefix("密码 ") for line in lines if line.startswith("密码 "))
    errors = []
    with sync_playwright() as p:
        browser = p.chromium.launch(channel="msedge", headless=True)
        page = browser.new_page(viewport={"width": 430, "height": 932})
        page.on("pageerror", lambda error: errors.append(str(error)))
        page.goto("http://127.0.0.1:18765/app/")
        page.locator(".mobile-banner button").click()
        page.locator("#apiAddress").fill("http://127.0.0.1:18765")
        page.locator("#username").fill("demo")
        page.locator("#password").fill(password)
        page.locator("#connectButton").click()
        expect(page.locator("#environmentBadge")).to_contain_text("网关连接", timeout=15000)
        expect(page.locator("#pulseSignalList")).to_contain_text("定制快讯")
        # A platform integration article must already exist from the model smoke.
        expect(page.locator("#pulseSignalList .content-title").first).to_be_visible(timeout=15000)
        page.locator("#pulseSignalList .content-title").first.click()
        expect(page.locator("#contentBody")).to_contain_text("引用与出处", timeout=15000)
        page.locator("#contentBody details summary").first.click()
        expect(page.locator("#contentBody")).to_contain_text("demo-regulatory")
        page.screenshot(path=str(ROOT / "artifacts/live-article.png"))
        page.locator("#contentOverlay").get_by_text("← 返回", exact=True).click()
        page.locator("#pulseSignalList").get_by_text("定制快讯", exact=True).click()
        page.locator("#briefPrompt").fill("请用测试源说明演示项目最新监管状态，注明合成测试。")
        page.locator("#contentBody").get_by_text("生成快讯", exact=True).click()
        expect(
            page.locator("#contentBody")
            .get_by_text("引用与出处", exact=True)
            .or_(page.locator(".content-failure"))
        ).to_be_visible(timeout=360000)
        assert page.locator(".content-failure").count() == 0, page.locator("#contentBody").inner_text()
        expect(page.locator("#contentBody")).to_contain_text("引用与出处", timeout=240000)
        page.screenshot(path=str(ROOT / "artifacts/live-custom.png"))
        page.locator("#contentOverlay").get_by_text("← 返回", exact=True).click()
        page.locator("#nav-topics").click()
        page.locator(".mcp-cta-btn").click()
        page.locator("#mcpPromptInput").fill(
            "持续跟踪演示项目监管进展，核对监管原件和企业披露，标记合成测试。"
        )
        page.locator("#compileButton").click()
        expect(page.locator("#createTopicButton")).to_be_enabled(timeout=240000)
        page.locator("#topicName").fill("后端联调专题")
        page.locator("#createTopicButton").click()
        expect(page.locator("#reportList")).to_contain_text("研究配置已保存", timeout=15000)
        page.locator("#reportList").get_by_text("运行专题", exact=True).click()
        expect(
            page.locator("#contentBody")
            .get_by_text("引用与出处", exact=True)
            .or_(page.locator(".content-failure"))
        ).to_be_visible(timeout=600000)
        assert page.locator(".content-failure").count() == 0, page.locator("#contentBody").inner_text()
        expect(page.locator("#contentBody")).to_contain_text("引用与出处", timeout=300000)
        page.screenshot(path=str(ROOT / "artifacts/live-topic.png"))
        assert not errors, errors
        browser.close()
    print(
        json.dumps(
            {
                "passed": True,
                "journeys": [
                    "platform_read",
                    "citation_snapshot",
                    "custom_brief",
                    "compile_preview",
                    "save_topic",
                    "run_topic",
                ],
                "javascript_errors": errors,
            },
            ensure_ascii=False,
        )
    )


if __name__ == "__main__":
    main()
