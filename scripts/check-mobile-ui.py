"""Mobile layout regressions with isolated sample responses (no live API calls).

Run: python scripts/check-mobile-ui.py --browser chrome
Requires Playwright and an installed Chrome, or --browser chromium after
`python -m playwright install chromium`.
"""
import argparse
import json
import re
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
    connected:{get:()=>true}, contentBackend:{get:()=>true}, canGenerate:{get:()=>true},
    homeColumns:{get:()=>Object.entries(readerColumns).map(([column_code, label]) =>
      ({column_code, label, labels: column_code === 'pharmacy' ? ['化学药','生物药','中药','制剂递送','药理机制'] : []}))}
  });
  mobileApi.request = async (path, {params} = {}) => {
    let data;
    if (path==='/feed' || path==='/articles/mine') {
      if (path==='/feed') window.lastFeedParams = params;
      data={items:params?.label === '化学药' ? [] : [article]};
    }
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
    page.locator("#pulseSignalList .content-title").wait_for()
    bounds = page.locator(".content-tags .pill").evaluate_all("""els => els.map(e => {
      const r=e.getBoundingClientRect(), p=e.closest('.content-article').getBoundingClientRect();
      return {text:e.textContent, fits:r.left>=p.left && r.right<=p.right+1};
    })""")
    assert all(item["fits"] for item in bounds), bounds
    assert not page.locator(".entity-tags").first.is_visible()
    page.screenshot(path=str(output / f"feed-{width}.png"))

    assert not page.locator('#scopeTriggerBtn, #homeQuickTopics, #pulseSubTabs').evaluate_all('items=>items.some(el=>el.getClientRects().length)')
    page.locator('.reader-tabs').get_by_role("button", name="我的快讯", exact=True).click()
    assert not page.locator("#pulseSubTabs").is_visible()
    page.locator('.reader-tabs').get_by_role("button", name="推荐快讯", exact=True).click()
    columns = page.get_by_role('navigation', name='首页栏目')
    assert columns.get_by_role('button').all_text_contents() == ['一线','监管','临床','科研','药学','产业']
    pharmacy = columns.get_by_role('button', name='药学')
    pharmacy.click()
    assert pharmacy.get_attribute('aria-pressed') == 'true'
    label = page.get_by_role('button', name='制剂递送', exact=True)
    assert label.evaluate("e => getComputedStyle(e).borderTopLeftRadius") == '99px'
    label.click()
    assert label.get_attribute('aria-pressed') == 'true'
    assert page.evaluate('lastFeedParams.column') == 'pharmacy'
    assert page.evaluate('lastFeedParams.label') == '制剂递送'
    pharmacy.click()
    assert pharmacy.get_attribute('aria-pressed') == 'false'
    assert page.evaluate("!('column' in lastFeedParams) && !('label' in lastFeedParams)")
    pharmacy.click()
    page.get_by_role('button', name='化学药', exact=True).click()
    page.get_by_text('化学药暂无已发布的快讯。', exact=True).wait_for()
    page.get_by_role('button', name='返回精选', exact=True).click()
    page.locator("#pulseSignalList .content-title").wait_for()

    page.get_by_role("button", name="任务记录", exact=True).click()
    page.get_by_text("事件范围：2026-12-01 至 2026-12-10（北京时间，含首尾日期）").wait_for()
    assert "2026-12-09 16:10（北京时间）" in page.locator("#contentBody").inner_text()
    assert "T00:00" not in page.locator("#contentBody").inner_text()
    page.evaluate("closeContentPanel()")

    page.locator("#pulseSignalList .content-title").click()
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
    page.locator('#briefPeriod').select_option('custom')
    page.locator("#briefStart").fill("2026-12-10")
    page.locator("#briefEnd").fill("2026-12-01")
    page.locator("#contentBody .primary-btn").click()
    assert "开始日期不能晚于结束日期" in page.locator(".content-form-status").inner_text()
    page.screenshot(path=str(output / f"composer-{width}.png"))
    page.evaluate("closeContentPanel()")


def verify_notifications(page):
    page.evaluate(FIXTURES)
    page.evaluate("""() => {
      window.noticeFixture = {items:[], total:0};
      const original = mobileApi.request;
      mobileApi.request = async (path, options) => {
        if(path==='/research/start') return {data:{job:{job_id:'job-submitted',kind:'brief',status:'queued'}}};
        if(path==='/articles/generate' || path==='/topics/topic-test/runs')
          return {data:{job_id:'job-submitted'}};
        if(path==='/jobs/job-submitted/status') return {data:{job_id:'job-submitted',status:'queued'}};
        if(path==='/notifications') return {data:{items:noticeFixture.items},total:noticeFixture.total};
        if(path==='/notifications/read') { noticeFixture={items:[],total:0}; return {data:{}}; }
        return original(path, options);
      };
      openBriefComposer();
    }""")
    page.locator('#briefPrompt').fill('测试异步生成')
    page.locator('#contentBody .primary-btn').click()
    page.locator('#pulseSignalList').get_by_text('排队中', exact=True).wait_for()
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
    page.locator(".login-brand img").evaluate("image => image.decode()")
    assert "bioradar-radar.webp" in page.locator(".login-brand").evaluate("e => getComputedStyle(e).backgroundImage")
    page.locator('#password').fill('temporary-test-value')
    page.screenshot(path=str(output / f'configuration-{width}.png'))
    assert page.evaluate('bioBack()')
    assert page.locator('#tab-profile').is_visible()
    assert page.locator('#password').input_value() == ''
    assert not page.locator('#environmentBadge').is_visible()
    page.locator('#tab-profile .profile-menu-item').nth(1).click()
    assert page.locator('#contentTitle').inner_text() == '使用说明'
    assert '提交后自动进入“我的专题”' in page.locator('#contentBody').inner_text()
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
    page.locator('#pulseSignalList .content-title').wait_for()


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


def verify_library(page, width, output):
    page.evaluate(FIXTURES)
    page.evaluate("""() => {
      window.channelFixture=null;window.channelSaved=null;window.channelRuns=0;
      const publicTheme={topic_id:'library-test',kind:'brief',source:'platform',status:'active',title:'ADC 监管动态',
        prompt:'持续关注 ADC 监管变化',lookback_days:7,config_revision:1,scope:{},schedule:{},
        available_content_count:1,recommendation_reason:'已有 1 篇内容可直接阅读',reports:{items:[{
          id:'layout-test',kind:'brief',title:'已有的监管快讯',summary:'已经生成的内容',published_at:'2026-12-10'}]}};
      const original=mobileApi.request;
      mobileApi.request=async(path,options={})=>{
        if(path==='/brief-channels') {
          if(options.body) {channelSaved=options.body;channelFixture={...options.body,topic_id:'channel-test',
            kind:'brief',source:'user',status:'active',config_revision:1,schedule:{},reports:{items:[]}};return {data:channelFixture};}
          return {data:{items:channelFixture?[channelFixture]:[],next_offset:null}};
        }
        if(path==='/brief-channels/channel-test') {
          if(options.body) {channelSaved=options.body;channelFixture={...channelFixture,...options.body,config_revision:2};}
          return {data:channelFixture};
        }
        if(path==='/brief-channels/channel-test/schedule') {channelFixture.schedule=options.body;return {data:channelFixture};}
        if(path==='/brief-channels/channel-test/runs') {channelRuns++;return {data:{job_id:'channel-job',status:'queued'}};}
        if(path==='/research/start') {
          channelRuns++;channelSaved=options.body;channelFixture={...options.body,topic_id:'channel-test',
            kind:options.body.kind,source:'user',status:'active',config_revision:1,schedule:options.body.schedule||{},reports:{items:[]}};
          return {data:{job:{job_id:'channel-job',kind:options.body.kind,status:'queued'},topic_id:'channel-test'}};
        }
        if(path==='/topic-library/following') return {data:{items:publicTheme.subscribed?[publicTheme]:[]}};
        if(path==='/topics/library-test/subscribe') {publicTheme.subscribed=options.body.push;return {data:{}};}
        if(path==='/jobs/channel-job/status') return {data:{status:'queued'}};
        if(path==='/topic-library') return {data:{items:[publicTheme],next_offset:null}};
        if(path==='/topics/library-test') return {data:publicTheme};
        if(path==='/topic-library/library-test/adopt') {
          channelFixture={...channelFixture,origin_topic_id:'library-test'};return {data:channelFixture};
        }
        return original(path,options);
      };
      openBriefChannels();
    }""")
    page.locator('#contentBody').get_by_role('button', name='定制快讯', exact=True).click()
    page.locator('#briefPrompt').fill('持续关注 ADC 监管审批进展')
    assert not page.locator('#researchAutomatic').is_checked()
    page.locator('#briefPeriod').select_option('30')
    page.get_by_text('更多设置（选填）',exact=True).click()
    page.locator('#researchAutomatic').check()
    page.get_by_role('button', name='生成并开启定时更新', exact=True).click()
    page.locator('#pulseSignalList').get_by_text('排队中', exact=True).wait_for()
    assert page.evaluate('channelRuns') == 1
    assert page.evaluate('channelSaved.schedule.lookback_days') == 30
    page.evaluate("openBriefChannel('channel-test')")
    page.get_by_text('手动生成查询最近 30 天', exact=True).wait_for()
    page.get_by_role('button', name='修改需求', exact=True).click()
    page.locator('#channelTitle').fill('更新后的快讯')
    page.get_by_role('button', name='保存定制快讯', exact=True).click()
    page.get_by_text('更新后的快讯', exact=True).wait_for()
    assert page.evaluate('channelSaved.expected_revision') == 1
    page.get_by_role('button', name='自动更新设置', exact=True).click()
    page.locator('#scheduleFrequency').select_option('daily')
    page.locator('#contentBody input[type=checkbox]').check()
    page.get_by_role('button', name='保存定时设置', exact=True).click()
    page.get_by_role('button', name='返回定制快讯', exact=True).click()
    page.get_by_role('button', name='生成新快讯', exact=True).wait_for()
    assert page.evaluate('channelFixture.schedule.enabled')
    assert not any(word in page.locator('#contentBody').inner_text() for word in ('undefined', 'null', 'false'))
    page.screenshot(path=str(output / f'brief-channel-{width}.png'))
    page.evaluate("openTopicLibrary('brief')")
    page.get_by_role('button', name='查看主题与已有内容', exact=True).click()
    page.get_by_role('button', name='已有的监管快讯', exact=True).wait_for()
    page.screenshot(path=str(output / f'topic-library-{width}.png'))
    page.get_by_role('button', name='已有的监管快讯', exact=True).click()
    page.locator('.reader-article').wait_for()
    assert page.evaluate('channelRuns') == 1, 'Reading shared content must not generate again'
    page.evaluate('bioBack()')
    page.get_by_role('button', name='关注', exact=True).click()
    page.get_by_role('button', name='已关注 · 取消', exact=True).wait_for()
    assert page.evaluate('channelRuns') == 1, 'Following must not generate'
    page.get_by_role('button', name='按我的需求生成', exact=True).click()
    assert page.locator('#briefPrompt').input_value() == '持续关注 ADC 监管变化'
    assert not page.locator('#researchAutomatic').is_checked()
    page.get_by_role('button', name='开始生成', exact=True).click()
    page.locator('#pulseSignalList').get_by_text('排队中', exact=True).wait_for()
    assert page.evaluate('channelRuns') == 2
    assert page.evaluate('document.documentElement.scrollWidth') <= width
    page.evaluate('closeContentPanel()')


def verify_brief_reader_flow(page, output):
    page.evaluate(FIXTURES)
    page.evaluate("""() => {
      const original=mobileApi.request;
      const request={prompt:'核对 ADC 药物申报进展',title:'ADC 申报',group_id:'brief-first'};
      const window={start:'2026-12-01T00:00:00+08:00',end:'2026-12-11T00:00:00+08:00'};
      const first={job_id:'brief-first',kind:'brief',status:'queued',brief_request:request,window};
      const retry={...first,job_id:'brief-retry'};
      const article={id:'brief-result',doc_id:'brief-result',title:'ADC 申报已受理',summary:'监管机构已受理一项申报。',
        unlinked_mentions:['待补充的对象'],commentary_stats:{folded_mention_count:1},
        blocks:[{type:'paragraph',block_id:'first',text:'监管机构已受理申报，仍在审评中。',nature:'fact'}]};
      globalThis.briefStage='idle';
      mobileApi.request=async(path,options={})=>{
        if(path==='/research/start') {
          if(options.body.retry_job_id){globalThis.retryBody=options.body;briefStage='retry';return {data:{job:retry}};}
          briefStage='queued';return {data:{job:first}};
        }
        if(path==='/jobs') {
          if(briefStage==='idle') return {data:[]};
          if(briefStage==='queued') return {data:[first]};
          const failed={...first,status:'failed',error_code:'evidence_insufficient'};
          if(briefStage==='failed')return {data:[failed]};
          return {data:[briefStage==='complete'?{...retry,status:'succeeded',result_id:article.id}:retry,failed]};
        }
        if(path==='/articles/mine') return {data:{items:briefStage==='complete'?[article]:[]}};
        if(path==='/articles/brief-result')return {data:article};
        if(path==='/topic-library/following'||path==='/brief-channels')return {data:{items:[]}};
        return original(path,options);
      };
    }""")
    page.set_viewport_size({'width':360,'height':740})
    page.get_by_role('button',name='＋ 定制快讯',exact=True).click()
    page.locator('#briefPrompt').fill('核对 ADC 药物申报进展')
    page.get_by_role('button',name='开始生成',exact=True).click()
    row=page.locator('[data-brief-id="brief-first"]')
    row.get_by_text('排队中',exact=True).wait_for()
    assert not page.locator('#contentOverlay').is_visible()
    assert page.get_by_role('button',name='我的快讯',exact=True).get_attribute('aria-pressed')=='true'
    page.evaluate("briefStage='failed'")
    row.get_by_role('button',name='调整并重试').click(timeout=11000)
    assert page.locator('#briefPrompt').input_value()=='核对 ADC 药物申报进展'
    assert page.locator('#briefStart').input_value()=='2026-12-01'
    assert page.locator('#briefEnd').input_value()=='2026-12-10'
    page.locator('#briefStart').fill('2026-11-30')
    page.get_by_role('button',name='重试生成',exact=True).click()
    row.get_by_text('排队中',exact=True).wait_for()
    assert page.evaluate('retryBody.retry_job_id')=='brief-first'
    assert page.evaluate('retryBody.date_range.start')=='2026-11-30'
    assert row.count()==1
    page.evaluate("briefStage='complete'")
    row.get_by_role('button',name='ADC 申报已受理',exact=True).wait_for(timeout=11000)
    page.screenshot(path=str(output/'brief-reader-ready.png'))
    row.get_by_role('button',name='ADC 申报已受理',exact=True).click()
    page.get_by_text('监管机构已受理申报，仍在审评中。',exact=True).wait_for()
    assert not page.get_by_text('文中另提及 待补充的对象',exact=True).is_visible()
    page.get_by_text('补充资料',exact=True).click()
    assert page.get_by_text('文中另提及 待补充的对象',exact=True).is_visible()
    page.evaluate('closeContentPanel()')
    for label in ('关注的主题','定时生成计划'):
        page.get_by_role('button',name=label,exact=True).click()
        assert page.locator('#contentTitle').inner_text()==label
        page.evaluate('closeContentPanel()')


def verify_reader_topics(page, width, output):
    page.evaluate(FIXTURES)
    page.evaluate("""() => {
      window.researchRequests=[];window.researchFailOnce=true;window.topicStage='queued';window.topicSubmitted=false;
      const report={id:'reader-report',doc_id:'reader-report',title:'ADC 竞争研究报告',summary:'临床证据与竞争差异',
        published_at:'2026-12-10 10:00',is_demo:true,exportable_formats:['docx'],
        toc:[{text:'核心判断',block_id:'heading'}],citations:[{id:'c1',card_id:'card1',citation_no:1,
          support_level:'stated_plan',support_note:'这项试验尚在计划阶段。',reader_sources:[{name:'公开研究资料',title:'临床试验计划'}]}],
        blocks:[{type:'heading',block_id:'heading',text:'核心判断'},
          {type:'paragraph',block_id:'p1',text:'试验计划推进。',nature:'judgment',citation_ids:['c1']}]};
      window.readerReport=report;
      const original=mobileApi.request;
      mobileApi.request=async(path,options={})=>{
        if(path==='/topics') return {data:{live_topics: options.params?.view==='mine' ?
          (topicSubmitted?[{topic_id:'mine-topic',title:'我的测试研究',source:'user',prompt:'测试研究问题',schedule:{},
            latest_job:{job_id:'new-report',status:topicStage},latest_report:topicStage==='succeeded'?report:null,
            publication_status:'pending'}]:[]) :
          [{topic_id:'public-topic',title:'平台测试研究',source:'platform',prompt:'测试公开研究',latest_report:report}],next_offset:null}};
        if(path==='/reports/reader-report')return {mock:true,data:readerReport};
        if(path==='/reports/reader-report/export'){window.exportRequested=options.params.format;return {data:{exported:true}};}
        if(path==='/topics/mine-topic/runs'){window.topicStage='queued';return {data:{job_id:'new-report',status:'queued'}};}
        if(path==='/research/start') {
          researchRequests.push(options.body);
          if(researchFailOnce){researchFailOnce=false;throw Error('连接暂时中断，请重试');}
          topicSubmitted=true;
          return {data:{job:{job_id:'new-report',kind:'topic_report',status:'queued'}}};
        }
        if(path==='/jobs/new-report/status') return {data:{job_id:'new-report',status:'queued'}};
        return original(path,options);
      };
      state.topicView='recommended';state.topic='';switchTab('topics');
    }""")
    page.get_by_role('button', name='阅读专题', exact=True).click()
    page.locator('.reader-report').wait_for()
    assert '演示数据' in page.locator('#contentBody').inner_text()
    page.locator('.article-toc summary').click()
    page.locator('.article-toc button').click()
    page.get_by_role('button', name='查看来源 1', exact=True).first.click()
    assert page.locator('#citation-1').get_attribute('open') is not None
    assert '尚在计划阶段' in page.locator('#contentBody').inner_text()
    page.get_by_role('button', name='导出 DOCX', exact=True).click()
    assert page.evaluate('exportRequested') == 'docx'
    page.evaluate('closeContentPanel()')
    page.locator('#reportList .reader-tabs').get_by_role('button', name='我的定制专题', exact=True).click()
    page.get_by_text('还没有定制专题。', exact=False).wait_for()
    page.get_by_role('button', name='＋ 定制专题', exact=True).click()
    page.locator('#topicPrompt').fill('比较 ADC 项目进展及临床证据')
    page.locator('#topicTitle').fill('我的测试研究')
    assert page.locator('#researchAutomatic').count() == 0
    page.get_by_text('更多要求（选填）', exact=True).click()
    page.locator('#topicExtra').fill('重点关注中国市场')
    page.screenshot(path=str(output / f'new-topic-{width}.png'))
    page.get_by_role('button', name='提交生成', exact=True).click()
    page.get_by_text('连接暂时中断，请重试', exact=True).wait_for()
    page.get_by_role('button', name='提交生成', exact=True).click()
    page.locator('.topic-reader-card').get_by_text('排队中', exact=True).wait_for()
    assert not page.locator('#contentOverlay').is_visible()
    assert page.evaluate('researchRequests.length') == 2
    assert page.evaluate('researchRequests[0].request_id===researchRequests[1].request_id')
    assert page.evaluate('researchRequests[1].kind') == 'topic_report'
    assert page.evaluate('researchRequests[1].additional_requirements') == '重点关注中国市场'
    assert page.evaluate('researchRequests[1].date_range || null') is None
    page.evaluate("topicStage='running'")
    page.locator('.topic-reader-card').get_by_text('正在生成', exact=True).wait_for(timeout=12000)
    page.screenshot(path=str(output / f'topic-pending-{width}.png'))
    page.evaluate("topicStage='failed'")
    page.get_by_role('button', name='重试生成', exact=True).wait_for(timeout=12000)
    page.get_by_role('button', name='重试生成', exact=True).click()
    page.locator('.topic-reader-card').get_by_text('排队中', exact=True).wait_for()
    page.evaluate("topicStage='succeeded'")
    page.get_by_role('button', name='阅读专题', exact=True).wait_for(timeout=12000)
    assert page.locator('.topic-reader-card').count() == 1
    page.locator('.topic-publication-note summary').click()
    assert '待平台审核' in page.locator('.topic-reader-card').inner_text()
    assert page.evaluate('document.documentElement.scrollWidth <= innerWidth')
    page.screenshot(path=str(output / f'topic-ready-{width}.png'))
    page.get_by_role('button', name='阅读专题', exact=True).click()
    page.locator('.reader-report').wait_for()
    page.evaluate("readerReport.withdrawn=true;openGeneratedArticle('reader-report',true)")
    page.get_by_text('本文已撤回', exact=True).wait_for()
    page.evaluate('closeContentPanel()')
    page.evaluate('refreshConnection()')
    assert page.evaluate('readerTrail.length') == 0


def verify_article_images(page):
    page.evaluate(FIXTURES)
    page.evaluate("""() => {
      const original=mobileApi.request;
      mobileApi.request=async(path,options)=>{
        if(path.startsWith('/media/'))return 'data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+j4MsAAAAASUVORK5CYII=';
        const result=await original(path,options);
        if(path==='/articles/layout-test')result.data.blocks=[{type:'paragraph',block_id:'text',text:'相关研究正文'},
          {type:'figure',block_id:'figure',media_sha256:'a'.repeat(64),caption:'研究原图',attribution:'原始来源署名'}];
        return result;
      };openGeneratedArticle('layout-test');
    }""")
    page.get_by_text('原始来源署名',exact=True).wait_for()
    page.wait_for_function("() => document.querySelector('.article-figure img')?.naturalWidth > 0")
    page.evaluate('closeContentPanel()')


def verify_late_root_response(page):
    page.evaluate(FIXTURES)
    page.evaluate("""() => {
      window.rootJobCalls=0;window.releaseFeed=null;
      const original=mobileApi.request;
      mobileApi.request=async(path,options={})=>{
        if(path==='/feed') return await new Promise(resolve=>{releaseFeed=()=>resolve({status:'normal',data:{items:[]}});});
        if(path==='/topics') {rootJobCalls++;return {data:{live_topics:[{topic_id:'pending-topic',title:'后台专题',
          latest_job:{job_id:'pending-report',status:rootJobCalls>=3?'failed':'queued'}}]}};}
        return original(path,options);
      };
      generatedFeed.mine=false;void renderGeneratedFeed();
      state.topicView='mine';switchTab('topics');
    }""")
    page.wait_for_function('() => rootJobCalls>=2 && releaseFeed!==null')
    page.evaluate('releaseFeed()')
    page.wait_for_function('() => rootJobCalls>=3', timeout=12000)
    page.get_by_role('button', name='重试生成', exact=True).wait_for()


def verify_processing(page, output):
    page.evaluate(FIXTURES)
    page.evaluate("""() => {
      window.progressFixture={job_id:'progress-test',kind:'brief',status:'queued'};
      window.progressCalls=0; window.historyCalls=0; window.progressOffline=false;
      const original=mobileApi.request;
      mobileApi.request=async (path, options)=>{
        if(path==='/jobs') { historyCalls++;return {data:[progressFixture]}; }
        if(path==='/jobs/progress-test/status') {
          progressCalls++;
          if(progressOffline) throw Error('offline');
          return {data:{...progressFixture}};
        }
        return original(path,options);
      };
      openContentPanel('任务进度');showTaskSubmitted(progressFixture,'brief');
    }""")
    page.get_by_text('正在排队，等待开始处理', exact=True).wait_for()
    assert page.locator('.processing-spinner').evaluate("e=>getComputedStyle(e).animationName") == 'none'
    page.emulate_media(reduced_motion='no-preference')
    assert page.locator('.processing-spinner').evaluate("e=>getComputedStyle(e).animationName") == 'processing-turn'
    before = page.locator('.processing-spinner').evaluate("e=>getComputedStyle(e).transform")
    page.wait_for_timeout(180)
    assert page.locator('.processing-spinner').evaluate("e=>getComputedStyle(e).transform") != before
    page.evaluate("progressFixture.status='running';progressFixture.progress={stage:'research',last_progress:'INTERNAL_MCP_TOOL'}")
    page.get_by_text('正在检索相关资料', exact=True).wait_for(timeout=8000)
    assert 'INTERNAL_MCP_TOOL' not in page.locator('#contentBody').inner_text()
    for width in (320, 360, 412):
        page.set_viewport_size({'width': width, 'height': 740})
        assert page.evaluate('document.documentElement.scrollWidth') <= width
        page.screenshot(path=str(output / f'processing-{width}.png'))
    page.evaluate('progressOffline=true')
    page.get_by_text('暂时无法更新进度，正在重新连接；任务不会因此取消。', exact=True).wait_for(timeout=8000)
    page.evaluate("progressOffline=false;progressFixture.status='succeeded';progressFixture.result_id='layout-test'")
    page.get_by_text('内容已生成，可以阅读了', exact=True).wait_for(timeout=8000)
    assert page.locator('.processing-spinner').count() == 0
    calls = page.evaluate('progressCalls')
    page.wait_for_timeout(3200)
    assert page.evaluate('progressCalls') == calls, 'Completed jobs must stop polling'
    page.get_by_role('button', name='查看内容', exact=True).click()
    page.locator('.reader-article').wait_for()

    # The list refreshes automatically, retaining unchanged rows and scroll position.
    page.evaluate("progressFixture.status='running';delete progressFixture.result_id;openContentJobs()")
    page.locator('.job-list .processing-spinner').wait_for()
    page.evaluate("window.originalJobRow=document.querySelector('.job-list article')")
    page.wait_for_timeout(5300)
    assert page.evaluate("originalJobRow===document.querySelector('.job-list article')")
    page.get_by_role('button', name='查看进度', exact=True).click()
    page.evaluate("progressFixture.status='failed';progressFixture.error_code='evidence_insufficient'")
    page.get_by_text('本次任务未生成内容', exact=True).wait_for(timeout=8000)
    assert page.locator('.processing-spinner').count() == 0
    assert '所选日期内的资料不足' in page.locator('#contentBody').inner_text()
    page.evaluate('openContentJobs()')
    page.get_by_text('未生成', exact=True).wait_for()
    calls = page.evaluate('historyCalls')
    page.wait_for_timeout(5300)
    assert page.evaluate('historyCalls') == calls, 'Idle history should not poll at the active frequency'
    page.evaluate("progressFixture.status='succeeded';progressFixture.result_id='layout-test';openContentJobs()")
    page.get_by_role('button', name='查看内容', exact=True).wait_for(timeout=8000)

    # Hidden pages pause requests; returning resumes, but a closed page stays stopped.
    page.evaluate("""()=>{
      progressFixture.status='running';openContentPanel('任务进度');showTaskSubmitted(progressFixture);
      Object.defineProperty(document,'hidden',{configurable:true,get:()=>true});
      document.dispatchEvent(new Event('visibilitychange'));
    }""")
    calls = page.evaluate('progressCalls')
    page.wait_for_timeout(3200)
    assert page.evaluate('progressCalls') == calls
    page.evaluate("delete document.hidden;document.dispatchEvent(new Event('visibilitychange'))")
    page.wait_for_function('(calls)=>progressCalls>calls', arg=calls)
    page.evaluate('closeContentPanel()')
    calls = page.evaluate('progressCalls')
    page.wait_for_timeout(3200)
    assert page.evaluate('progressCalls') == calls

    # A late response cannot overwrite another screen after navigating away.
    page.evaluate("""()=>{
      const original=mobileApi.request;
      mobileApi.request=(path,options)=>path==='/jobs/progress-test/status'
        ? new Promise(resolve=>{window.finishOldProgress=resolve}) : original(path,options);
      openContentPanel('任务进度');showTaskSubmitted(progressFixture);
      openBriefComposer();finishOldProgress({data:{status:'succeeded',result_id:'layout-test'}});
    }""")
    assert page.locator('#briefPrompt').is_visible()
    assert page.locator('.processing-result').count() == 0
    page.evaluate('closeContentPanel()')
    page.emulate_media(reduced_motion='reduce')


def verify_progress_errors(page):
    """Exercise real API error classification, including the backend's unresolved 404 envelope."""
    response_status = [401]

    def reply(route):
        path = route.request.url.split('/api/v1/mobile', 1)[-1]
        status = 200
        envelope = {'status': 'normal', 'data': {}}
        if path == '/auth/login':
            envelope['data'] = {'token': 'test-only', 'capabilities': {'generated_content': True}}
        elif path == '/topics/mcp-compile':
            envelope['data'] = {'job_id': 'error-test'}
        elif path.startswith('/jobs'):
            status = response_status[0]
            envelope = {'code': status, 'status': 'unresolved', 'message': '任务不存在或无权访问', 'data': {}}
        route.fulfill(status=status, content_type='application/json', body=json.dumps(envelope))

    page.route('**/api/v1/mobile/**', reply)
    page.evaluate("async()=>{await mobileApi.connect(location.origin,'test','test');closeSettings();}")
    for code in (401, 403, 404):
        response_status[0] = code
        error = page.evaluate("""async()=>{
          try { await mobileApi.request('/jobs/error-test/status'); }
          catch(e) { return {status:e.httpStatus,retryable:e.retryable}; }
        }""")
        assert error == {'status': code, 'retryable': False}, error
        page.evaluate("openContentPanel('任务进度');showTaskSubmitted({job_id:'error-test'});")
        page.get_by_text('无法查询任务进度', exact=True).wait_for()
        assert page.locator('.processing-spinner').count() == 0
        if code in (401, 403):
            assert page.get_by_role('button', name='前往配置', exact=True).is_visible()
        page.evaluate('closeContentPanel();openContentJobs()')
        page.get_by_role('button', name='重试', exact=True).wait_for()
        page.evaluate("closeContentPanel();openMcpBuilder('测试生成研究提纲');compileTopic()")
        page.wait_for_function("!$('compileButton').disabled")
        assert page.locator('.is-working').count() == 0
        assert '重新连接' not in page.locator('#mcpPreviewText').inner_text()
        page.evaluate('closeMcpBuilder()')
    for code in (408, 429, 503):
        response_status[0] = code
        assert page.evaluate("""async()=>{
          try { await mobileApi.request('/jobs/error-test/status'); } catch(e) { return e.retryable; }
        }""")


def main():
    # Browser fixtures bypass WebView's allowlist, so verify packaged entry resources too.
    html = (ROOT / 'app/src/main/assets/index.html').read_text('utf-8')
    native = (ROOT / 'app/src/main/java/cn/bioradar/mobile/MainActivity.java').read_text('utf-8')
    allowed = set(re.findall(r'"(/[^"\s]+)",\s*"(?:application/javascript|text/css)"', native))
    references = re.findall(r'(?:src|href)="([^"\s]+\.(?:js|css))"', html)
    assert all('/'+path in allowed for path in references), 'Native WebView must serve every entry script/style'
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
                verify_library(page, width, output)
                verify_reader_topics(page, width, output)
            verify_brief_reader_flow(page, output)
            verify_notifications(page)
            verify_schedule(page)
            verify_anonymous_navigation(page)
            verify_article_images(page)
            verify_late_root_response(page)
            verify_processing(page, output)
            values = page.evaluate("""[
              readerTime('2026-12-09T18:00:00Z'),readerTime('2026-12-09 16:10'),readerTime('bad-date'),
              eventWindowLabel({start:'2026-12-09T16:00:00Z',end:'2026-12-10T16:00:00Z'}),
              eventWindowLabel({start:'2026-12-10T01:00:00+08:00',end:'2026-12-10T02:00:00+08:00'})
            ]""")
            assert values == ["2026-12-10 02:00", "2026-12-09 16:10", "", "2026-12-10（北京时间）",
                              "2026-12-10 01:00 至 2026-12-10 02:00（北京时间，不含结束时刻）"], values
            error_page = context.new_page()
            error_page.on("pageerror", lambda error: errors.append(str(error)))
            error_page.goto(f"http://127.0.0.1:{server.server_port}")
            error_page.wait_for_function("typeof openBriefComposer === 'function'")
            verify_progress_errors(error_page)
            error_page.close()
            assert not errors, errors
            print(json.dumps({"widths": [320, 360, 412], "checks": "passed", "page_errors": errors}, ensure_ascii=False))
            browser.close()
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)


if __name__ == "__main__":
    main()
