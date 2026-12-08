"""Exercise the packaged UI with offline fixtures and the supplied HTTP Mock."""
import contextlib
import functools
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from runpy import run_path
from threading import Thread

from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parents[1]
ASSETS = ROOT / "app/src/main/assets"


@contextlib.contextmanager
def serve(handler):
    with ThreadingHTTPServer(("127.0.0.1", 0), handler) as server:
        Thread(target=server.serve_forever, daemon=True).start()
        try:
            yield f"http://127.0.0.1:{server.server_port}"
        finally:
            server.shutdown()


def motion(page):
    overlay = page.locator("#scopeBackdrop")
    page.emulate_media(reduced_motion="no-preference")
    page.locator("#scopeTriggerBtn").click()
    expect(overlay).to_be_visible()
    assert overlay.evaluate("(layer) => getComputedStyle(layer).transitionDuration.split(',')[0]") == "0.15s"
    page.keyboard.press("Escape")
    assert overlay.evaluate("(layer) => layer.inert")
    expect(overlay).to_be_hidden()
    page.emulate_media(reduced_motion="reduce")
    page.locator("#nav-topics").click()
    expect(page.locator("#tab-topics")).to_have_css("animation-name", "none")
    page.locator("#nav-pulse").click()
    page.locator("#scopeTriggerBtn").click()
    expect(overlay.locator(".scope-panel")).to_have_css("transition-duration", "0s")
    page.keyboard.press("Escape")
    expect(overlay).to_be_hidden()
    page.emulate_media(reduced_motion="no-preference")


def touch_feedback(page):
    page.evaluate("""() => {
        window.ripplePoints = [];
        new MutationObserver(records => {
            for (const record of records) {
                for (const ripple of record.addedNodes) {
                    window.ripplePoints.push([parseFloat(ripple.style.left), parseFloat(ripple.style.top)]);
                }
            }
        }).observe(document.querySelector('.touch-feedback'), {childList: true});
    }""")
    point = page.locator("#environmentBadge").bounding_box()
    x, y = round(point["x"] + point["width"] / 2), round(point["y"] + point["height"] / 2)
    page.mouse.click(x, y)
    assert page.evaluate("window.ripplePoints") == [[x, y]]
    expect(page.locator(".tap-ripple")).to_have_count(0)
    page.mouse.move(x, y)
    page.mouse.down()
    page.mouse.move(x, y + 60)
    page.mouse.move(x, y)
    page.mouse.up()
    assert len(page.evaluate("window.ripplePoints")) == 1
    page.emulate_media(reduced_motion="reduce")
    page.mouse.click(x, y)
    assert len(page.evaluate("window.ripplePoints")) == 1
    page.emulate_media(reduced_motion="no-preference")


def offline(page):
    expect(page.locator("#pulseSignalList .signal-row")).to_have_count(5)
    page.locator("#scopeTriggerBtn").click()
    page.get_by_role("button", name="长三角对标", exact=True).click()
    page.get_by_role("button", name="应用视域").click()
    expect(page.locator("#pulseSignalList")).to_contain_text("内置样例仅覆盖")
    page.locator("#scopeTriggerBtn").click()
    page.get_by_role("button", name="重置默认").click()
    page.get_by_role("button", name="应用视域").click()
    expect(page.locator("#pulseSignalList .signal-row")).to_have_count(5)
    page.locator(".search-pill").click()
    page.locator("#searchInput").fill("尼莫地平")
    page.locator("#searchInput").press("Enter")
    page.locator("#searchResults .result-button").first.click()
    page.get_by_role("button", name="L3 产品").click()
    expect(page.locator("#objPageBody")).to_contain_text("上市许可持有人（MAH）")
    expect(page.locator("#objPageBody")).to_contain_text("生产企业")
    page.keyboard.press("Escape")
    page.keyboard.press("Escape")
    page.locator("#nav-ask").click()
    page.locator("#aiInput").fill("查询尼莫地平持有人")
    page.locator("#aiInput").press("Enter")
    expect(page.locator("#chatFeed")).to_contain_text("确定事实")
    expect(page.locator("#chatFeed")).to_contain_text("可能相关")
    page.locator("#chatFeed .cite-btn").first.click()
    expect(page.locator("#provSheetContent")).to_contain_text("vid_nimodipine_l3")
    page.keyboard.press("Escape")
    page.get_by_role("button", name="把此问题转为活专题").click()
    page.locator("#compileButton").click()
    expect(page.locator("#mcpPreviewText")).to_contain_text("未执行实时检索")
    page.locator("#topicName").fill("验收专题")
    page.locator("#createTopicButton").click()
    expect(page.locator("#reportList")).to_contain_text("配方已保存在本机")
    page.reload()
    expect(page.locator("#homeQuickTopics")).to_contain_text("验收专题")
    page.locator("#nav-radar").click()
    expect(page.locator("#radarDetails")).to_contain_text("前沿赛道季度态势")
    page.locator("#radarCnBtn").click()
    expect(page.locator("#radarKpis")).to_contain_text("600家")
    page.locator("#nav-calendar").click()
    expect(page.locator("#calList .cal-card")).to_have_count(4)
    page.locator("#calList .remind-btn").first.click()
    expect(page.locator("#calList .remind-btn").first).to_contain_text("已关注")
    page.get_by_role("button", name="下个月").click()
    expect(page.locator("#calList .cal-card")).to_have_count(1)
    expect(page.locator("#calList")).to_contain_text("中药保护")


def connected(page, api):
    page.get_by_role("button", name="连接设置").click()
    page.locator("#apiAddress").fill(api)
    page.locator("#username").fill("demo")
    page.locator("#password").fill("demo")
    page.locator("#connectButton").click()
    expect(page.locator("#environmentBadge")).to_contain_text("网关连接")
    expect(page.locator("#pulseSignalList .signal-row")).to_have_count(5)
    page.evaluate("openProvenance('bad-id')")
    expect(page.locator("#provSheetContent")).to_contain_text("该版本的原件暂不可用")
    page.keyboard.press("Escape")
    page.evaluate("openObjectPage('bad-object')")
    expect(page.locator("#objPageBody")).to_contain_text("与该编号相符")
    page.keyboard.press("Escape")
    page.evaluate("openProvenance('vid_innovent_p19')")
    expect(page.locator("#provSheetContent img")).to_be_visible()
    page.keyboard.press("Escape")
    page.locator("#nav-topics").click()
    page.locator(".mcp-cta-btn").click()
    page.locator("#compileButton").click()
    expect(page.locator("#mcpPreviewText")).to_contain_text("匹配动态")
    page.locator("#topicName").fill("接口验收专题")
    page.locator("#createTopicButton").click()
    expect(page.locator("#reportList")).to_contain_text("接口验收专题")
    page.locator("#nav-pulse").click()
    expect(page.locator("#homeQuickTopics")).to_contain_text("接口验收专题")


def main():
    mock = run_path(str(ROOT / "BioRadar-APP接口契约与Mock服务-v1.1(1)/BioRadar-APP接口契约与Mock服务-v1.1/mock_server.py"))
    assets = functools.partial(SimpleHTTPRequestHandler, directory=ASSETS)
    with serve(assets) as origin, serve(mock["MockHandler"]) as api, sync_playwright() as playwright:
        browser = playwright.chromium.launch(channel="msedge")
        page = browser.new_page(viewport={"width": 393, "height": 780}, is_mobile=True, has_touch=True)
        errors = []
        page.on("pageerror", lambda error: errors.append(str(error)))
        page.goto(origin, wait_until="domcontentloaded")
        motion(page)
        touch_feedback(page)
        offline(page)
        connected(page, api)
        assert not errors, errors
        browser.close()
    print("Offline and Mock mobile client journeys passed.")


if __name__ == "__main__":
    main()
