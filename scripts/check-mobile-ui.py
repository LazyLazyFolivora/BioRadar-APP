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
    else if (path==='/notifications') data={items:[]};
    else if (path==='/meta') data={sources:[{name:'测试资料来源'}],not_connected:[]};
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


def verify_notifications(page):
    page.evaluate("""() => {
      window.noticeFixture = {items:[], total:0};
      const original = mobileApi.request;
      mobileApi.request = async (path, options) => {
        if(path==='/articles/generate' || path==='/topics/topic-test/runs')
          return {data:{job_id:'job-submitted'}};
        if(path==='/notifications') return {data:{items:noticeFixture.items},total:noticeFixture.total};
        if(path==='/notifications/read') { noticeFixture={items:[],total:0}; return {data:{}}; }
        return original(path, options);
      };
      openBriefComposer();
    }""")
    page.locator('#briefPrompt').fill('测试异步生成')
    page.locator('#contentBody .primary-btn').click()
    page.get_by_text('任务已提交。', exact=False).wait_for()
    page.get_by_role('button', name='先去浏览', exact=True).click()
    assert not page.locator('#contentOverlay').is_visible()
    page.evaluate("""async () => {
      noticeFixture={total:1,items:[{notice_id:'notice-one',title:'你提交的内容已生成',
        summary:'你的快讯已生成，点击查看内容。',doc_id:'layout-test',doc_type:'article',read:false}]};
      await refreshInAppNotifications();
    }""")
    assert page.locator('#inAppNotice').is_visible()
    assert page.locator('#notificationDot').is_visible()
    assert page.locator('#headerNotifications').get_attribute('aria-label') == '通知，1 条未读'
    page.evaluate("openLayer('provBackdrop')")
    page.locator('#inAppNotice button').first.click()
    assert not page.locator('#provBackdrop').is_visible()
    assert page.locator('#contentHeaderActions').get_by_role('button', name='全部标为已读').is_visible()
    assert page.locator('#contentBody').get_by_role('button', name='全部标为已读').count() == 0
    page.get_by_role('button', name='查看内容', exact=True).click()
    page.locator('.reader-article').wait_for()
    assert not page.locator('#inAppNotice').is_visible()
    assert not page.locator('#notificationDot').is_visible()
    assert page.locator('#contentHeaderActions').inner_text() == ''
    page.evaluate("generateTopicReport('topic-test')")
    page.get_by_text('任务已提交。', exact=False).wait_for()
    # A reply from the previous account must not display after a connection switch.
    page.evaluate("""async () => {
      const original=mobileApi.request;
      let complete;
      mobileApi.request=()=>new Promise(resolve=>{complete=resolve});
      const pending=refreshInAppNotifications();
      mobileApi.request=original;
      resetInAppNotifications();
      complete({total:1,data:{items:[{notice_id:'old-user',title:'Old account'}]}});
      await pending;
    }""")
    assert not page.locator('#inAppNotice').is_visible()


def verify_schedule(page):
    page.evaluate("""() => {
      window.savedSchedule=null;
      const original=mobileApi.request;
      mobileApi.request=async (path,options) => {
        if(path==='/topics/schedule-test/schedule') {
          savedSchedule=options.body;
          return {data:{schedule:{...savedSchedule,next_run_at:'2026-12-14T01:30:00Z'}}};
        }
        if(path==='/topics/schedule-test') return {data:{source:'user',label:'定时测试专题',schedule:{}}};
        return original(path,options);
      };
      openTopicSchedule('schedule-test');
    }""")
    page.get_by_label('开启定时生成').wait_for()
    assert not page.get_by_label('开启定时生成').is_checked()
    page.get_by_label('开启定时生成').check()
    page.get_by_label('执行频率').select_option('daily')
    assert not page.locator('#scheduleWeekday').is_visible()
    page.get_by_label('执行频率').select_option('weekly')
    assert page.locator('#scheduleWeekday').is_visible()
    page.get_by_label('星期', exact=True).select_option('0')
    page.get_by_label('提交时间（北京时间）').fill('09:30')
    page.get_by_label('每次查询最近多少天').fill('0')
    page.get_by_role('button', name='保存定时设置', exact=True).click()
    assert page.evaluate('savedSchedule') is None
    page.get_by_label('每次查询最近多少天').fill('7')
    page.get_by_role('button', name='保存定时设置', exact=True).click()
    page.get_by_text('已保存。', exact=False).wait_for()
    assert page.evaluate('savedSchedule') == {"enabled":True,"frequency":"weekly","weekday":0,
                                             "hour":9,"minute":30,"lookback_days":7}
    assert '2026-12-14 09:30' in page.locator('#contentBody').inner_text()
    page.evaluate("closeContentPanel()")


def verify_profile_navigation(page, width, output):
    assert page.locator('.mobile-banner').count() == 0
    assert not page.locator('#environmentBadge').is_visible()
    assert page.locator('.bottom-nav .nav-item').count() == 6
    sizes = page.locator('.bottom-nav .nav-item').evaluate_all("""els=>els.map(el=>{
      const r=el.getBoundingClientRect();return {width:r.width,height:r.height,right:r.right};
    })""")
    assert all(r['width'] >= 44 and r['height'] >= 44 and r['right'] <= width + 1 for r in sizes), sizes
    assert page.locator('#pulseSignalList').get_by_role('button', name='通知', exact=True).count() == 0
    assert page.locator('#pulseSignalList').get_by_role('button', name='任务记录', exact=True).count() == 0
    assert page.locator('#pulseSignalList').get_by_role('button', name='数据说明', exact=True).count() == 0
    for tab in ('topics', 'ask', 'profile', 'pulse'):
        page.locator('#nav-' + tab).click()
        assert page.locator('#tab-' + tab + ' #headerNotifications').is_visible()
        for identity in ('headerNotifications', 'headerTasks'):
            box = page.locator('#' + identity).bounding_box()
            assert box['width'] >= 44 and box['x'] + box['width'] <= width + 1, box
    page.locator('#nav-profile').click()
    page.screenshot(path=str(output / f'profile-{width}.png'))
    page.locator('#tab-profile .profile-menu-item').nth(0).click()
    assert page.locator('#settingsOverlay').is_visible()
    assert page.locator('#environmentBadge').is_visible()
    page.locator('#password').fill('temporary-test-value')
    page.screenshot(path=str(output / f'configuration-{width}.png'))
    assert page.evaluate('bioBack()')
    assert page.locator('#tab-profile').is_visible()
    assert page.locator('#password').input_value() == ''
    assert not page.locator('#environmentBadge').is_visible()
    page.locator('#tab-profile .profile-menu-item').nth(1).click()
    assert page.locator('#contentTitle').inner_text() == '使用说明'
    assert '保存专题只保存研究需求' in page.locator('#contentBody').inner_text()
    page.evaluate('bioBack()')
    assert page.locator('#tab-profile').is_visible()
    page.locator('#tab-profile .profile-menu-item').nth(2).click()
    page.get_by_text('测试资料来源', exact=True).wait_for()
    page.evaluate('bioBack()')
    page.locator('#headerNotifications').click()
    assert page.locator('#contentTitle').inner_text() == '通知'
    assert page.evaluate('state.pulseCategory') == 'all'
    page.get_by_role('button', name='全部标为已读', exact=True).wait_for()
    page.evaluate('bioBack()')
    page.locator('#nav-pulse').click()
    page.locator('.content-title').wait_for()


def verify_anonymous_navigation(page):
    page.evaluate("""()=>{
      window.savedApiProperties=Object.getOwnPropertyDescriptors(mobileApi);
      Object.defineProperties(mobileApi,{
        connected:{get:()=>false},contentBackend:{get:()=>false},canGenerate:{get:()=>false}
      });
      refreshConnection('profile');openNotificationEntry();
    }""")
    page.get_by_role('button', name='前往配置', exact=True).click()
    assert page.locator('#settingsOverlay').is_visible()
    assert page.locator('#tab-profile').is_visible()
    page.evaluate("""()=>{closeSettings();Object.defineProperties(mobileApi,savedApiProperties);refreshConnection('profile');}""")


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
                verify_profile_navigation(page, width, output)
            verify_notifications(page)
            verify_schedule(page)
            verify_anonymous_navigation(page)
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
