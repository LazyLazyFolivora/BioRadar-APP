"""Mobile layout regressions with isolated sample responses (no live API calls).

Run: python scripts/check-mobile-ui.py --browser chrome
Requires Playwright and an installed Chrome, or --browser chromium after
`python -m playwright install chromium`.
"""
import argparse
import json
import threading
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]


class QuietHandler(SimpleHTTPRequestHandler):
    def log_message(self, *_args):
        pass


FIXTURES = """() => {
  const article = {id:'layout-test', title:'测试文章：长标题与监管进展',
    summary:'用于布局验证的合成摘要。', published_at:'2026-12-09T08:10:00Z',
    tags:['监管', '临床进展', '原发性中枢神经系统淋巴瘤', 'LONG_TAG_'.repeat(12)],
    sections:[{heading:'测试正文',text:'合成资料段落。'.repeat(100),citation_ids:['source-test']}],
    citations:[{card_id:'source-test',reader_sources:[{name:'测试来源',version_id:'test-source'}]}]};
  Object.defineProperties(mobileApi, {
    connected:{get:()=>true}, contentBackend:{get:()=>true}, canGenerate:{get:()=>true}
  });
  mobileApi.request = async path => {
    let data;
    if (path==='/feed' || path==='/articles/mine') data={items:[article]};
    else if (path==='/topics') data={live_topics:[],next_offset:null};
    else if (path==='/jobs') data=[{job_id:'job-test',kind:'brief',status:'succeeded',
      created_at:'2026-12-09T08:10:00Z',window:{start:'2026-12-01T00:00:00+08:00',end:'2026-12-11T00:00:00+08:00'}}];
    else if (path==='/articles/layout-test') data=article;
    else throw Error('Unexpected test request: '+path);
    return {status:'normal',message:'ok',data};
  };
  refreshConnection(); closeSettings();
}"""


def verify(page, width, output):
    page.set_viewport_size({"width": width, "height": 740})
    page.evaluate(FIXTURES)
    page.locator(".content-title").wait_for()
    bounds = page.locator(".content-tags .pill").evaluate_all("""els => els.map(e => {
      const r=e.getBoundingClientRect(), p=e.closest('.content-article').getBoundingClientRect();
      return {text:e.textContent, fits:r.left>=p.left && r.right<=p.right+1};
    })""")
    assert all(item["fits"] for item in bounds), bounds
    assert not page.locator(".entity-tags").first.is_visible()
    page.screenshot(path=str(output / f"feed-{width}.png"))

    page.get_by_role("button", name="我的快讯", exact=True).click()
    assert not page.locator("#pulseSubTabs").is_visible()
    page.get_by_role("button", name="返回平台快讯", exact=True).click()
    assert page.locator("#pulseSubTabs").is_visible()

    page.get_by_role("button", name="任务记录", exact=True).click()
    page.get_by_text("事件范围：2026-12-01 至 2026-12-10（北京时间，含首尾日期）").wait_for()
    assert "2026-12-09 16:10（北京时间）" in page.locator("#contentBody").inner_text()
    assert "T00:00" not in page.locator("#contentBody").inner_text()
    page.evaluate("closeContentPanel()")

    page.locator(".content-title").click()
    page.locator(".reader-article").wait_for()
    page.evaluate("$('contentBody').scrollTop=300;openLayer('provBackdrop')")
    assert page.evaluate("bioBack()")
    assert page.locator("#contentOverlay").is_visible()
    assert not page.locator("#provBackdrop").is_visible()
    assert page.evaluate("$('contentBody').scrollTop") == 300
    page.evaluate("bioBack()")
    assert not page.locator("#contentOverlay").is_visible()

    page.evaluate("openBriefComposer()")
    assert not page.locator(".content-form-status").is_visible()
    title = page.locator("#contentTitle").bounding_box()
    assert abs(title["x"] + title["width"] / 2 - width / 2) < 2, title
    page.locator("#contentBody .primary-btn").click()
    assert page.locator(".content-form-status").is_visible()
    assert "请填写" in page.locator(".content-form-status").inner_text()
    page.locator("#briefPrompt").fill("测试监管进展")
    page.locator("#briefStart").fill("2026-12-10")
    page.locator("#briefEnd").fill("2026-12-01")
    page.locator("#contentBody .primary-btn").click()
    assert "开始日期不能晚于结束日期" in page.locator(".content-form-status").inner_text()
    page.screenshot(path=str(output / f"composer-{width}.png"))
    page.evaluate("closeContentPanel()")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--browser", default="chrome", choices=["chrome", "chromium"])
    args = parser.parse_args()
    output = ROOT / "backend/artifacts/mobile-layout"
    output.mkdir(parents=True, exist_ok=True)
    server = ThreadingHTTPServer(("127.0.0.1", 0), partial(QuietHandler, directory=str(ROOT / "app/src/main/assets")))
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch(headless=True, **({"channel": "chrome"} if args.browser == "chrome" else {}))
            context = browser.new_context(locale="en-US", timezone_id="America/Los_Angeles", reduced_motion="reduce")
            page = context.new_page()
            errors = []
            page.on("pageerror", lambda error: errors.append(str(error)))
            page.goto(f"http://127.0.0.1:{server.server_port}")
            page.wait_for_function("typeof openBriefComposer === 'function'")
            for width in (320, 360, 412):
                verify(page, width, output)
            values = page.evaluate("""[
              readerTime('2026-12-09T18:00:00Z'),readerTime('2026-12-09 16:10'),readerTime('bad-date'),
              eventWindowLabel({start:'2026-12-09T16:00:00Z',end:'2026-12-10T16:00:00Z'}),
              eventWindowLabel({start:'2026-12-10T01:00:00+08:00',end:'2026-12-10T02:00:00+08:00'})
            ]""")
            assert values == ["2026-12-10 02:00", "2026-12-09 16:10", "", "2026-12-10（北京时间）",
                              "2026-12-10 01:00 至 2026-12-10 02:00（北京时间，不含结束时刻）"], values
            assert not errors, errors
            print(json.dumps({"widths": [320, 360, 412], "checks": "passed", "page_errors": errors}, ensure_ascii=False))
            browser.close()
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)


if __name__ == "__main__":
    main()
