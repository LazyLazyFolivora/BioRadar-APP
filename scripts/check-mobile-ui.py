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
  const article = {id:'layout-test', title:'测试文章：长标题与监管进展', column_code:'regulatory',
    summary:'用于布局验证的合成摘要。', published_at:'2026-12-09T08:10:00Z',
    tags:['监管', '临床进展', '原发性中枢神经系统淋巴瘤', 'LONG_TAG_'.repeat(12)],
    sections:[{heading:'测试正文',text:'合成资料[1]。重复引用[1]。'+'合成资料段落。'.repeat(100),citation_ids:['source-test']}],
    citations:[{id:'c1',card_id:'source-test',reader_sources:[{name:'测试来源',version_id:'test-source'}]}]};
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
    else if (path==='/tags/empty/feed') data={items:[],tag:{label:'空标签'}};
    else if (path==='/tags/empty/summary') data={blocks:[{type:'paragraph',text:'无匹配时不应显示概况'}]};
    else if (path==='/topics') data={live_topics:[],next_offset:null};
    else if (path==='/notifications') data={items:[]};
    else if (path==='/meta') data={sources:[{name:'测试资料来源'}],not_connected:[]};
    else if (path==='/jobs') data=[{job_id:'job-test',kind:'brief',status:'succeeded',
      created_at:'2026-12-09T08:10:00Z',window:{start:'2026-12-01T00:00:00+08:00',end:'2026-12-11T00:00:00+08:00'}}];
    else if (path==='/articles/layout-test') data=article;
    else if (path==='/docs/layout-test/feedback') data={my_mark:'useful'};
    else throw Error('Unexpected test request: '+path);
    return {status:'normal',message:'ok',data};
  };
  refreshConnection(); closeSettings();
}"""


def choose(page, trigger, value):
    trigger.click()
    sheet = page.locator('.choice-sheet[open]')
    assert sheet.locator('[aria-pressed=true]').count() == 1
    sheet.locator(f'.choice-list button[value="{value}"]').click()
    assert not sheet.count()


def verify(page, width, output):
    page.set_viewport_size({"width": width, "height": 740})
    page.evaluate(FIXTURES)
    page.locator("#pulseSignalList .content-title").wait_for()
    bounds = page.locator(".content-tags .pill:visible").evaluate_all("""els => els.map(e => {
      const r=e.getBoundingClientRect(), p=e.closest('.content-article').getBoundingClientRect();
      return {text:e.textContent, fits:r.left>=p.left && r.right<=p.right+1};
    })""")
    assert bounds and all(item["fits"] for item in bounds), bounds
    assert not page.locator(".entity-tags").first.is_visible()
    page.screenshot(path=str(output / f"feed-{width}.png"))

    # Reproduce a partially scrolled feed and the smaller viewport with the IME open.
    page.locator("#pulseSignalList").evaluate("el => el.style.minHeight = '1200px'")
    page.locator("#appBody").evaluate("el => el.scrollTop = 20")
    header_visible = """() => {
      const body = document.querySelector('#appBody');
      const header = document.querySelector('.pulse-header').getBoundingClientRect();
      return body.scrollTop === 20 && header.top >= 0 &&
        Math.abs(header.top - body.getBoundingClientRect().top) < 1;
    }"""
    page.wait_for_function(header_visible)
    page.locator(".pulse-search-row .search-pill").click()
    page.locator("#searchInput").focus()
    page.set_viewport_size({"width": width, "height": 420})
    assert page.locator("#searchInput").evaluate("""input => {
      const field = input.closest('.search-field');
      const outer = field.getBoundingClientRect(), inner = input.getBoundingClientRect();
      const css = getComputedStyle(input);
      return input.matches(':focus') && css.outlineStyle === 'none' && css.borderTopWidth === '0px'
        && getComputedStyle(field).boxShadow !== 'none' && outer.top >= 0
        && inner.top >= outer.top && inner.bottom <= outer.bottom;
    }""")
    page.set_viewport_size({"width": width, "height": 740})
    page.locator("#searchOverlay .search-page-header > button").click()
    page.wait_for_function(header_visible)
    page.locator("#appBody").evaluate("el => el.scrollTop = 0")
    page.locator("#pulseSignalList").evaluate("el => el.style.removeProperty('min-height')")

    assert not page.locator('#scopeTriggerBtn, #homeQuickTopics, #pulseSubTabs').evaluate_all('items=>items.some(el=>el.getClientRects().length)')
    assert not page.locator('#newBriefEntry, #briefPrompt').count()
    assert '我的快讯' not in page.locator('#tab-pulse').inner_text()
    columns = page.get_by_role('navigation', name='首页栏目')
    assert columns.get_by_role('button').all_text_contents() == ['一线','监管','临床','科研','药学','产业']
    assert columns.evaluate('el=>el.scrollWidth<=el.clientWidth')
    selected = columns.locator('[aria-pressed=true]')
    assert selected.count() == 0
    assert page.evaluate("!('column' in lastFeedParams) && !('label' in lastFeedParams)")
    page.screenshot(path=str(output / f'platform-feed-{width}.png'))
    tags = page.locator('#pulseSignalList .content-tags .pill')
    headline = page.locator('#pulseSignalList .home-articles .content-title').first
    headline_color = headline.evaluate('el => getComputedStyle(el).color')
    regulatory = columns.get_by_role('button', name='监管')
    assert tags.all_text_contents().count('监管') == 1
    regulatory.click()
    assert '监管' not in tags.all_text_contents()
    assert '临床进展' in tags.all_text_contents()
    assert headline.evaluate('el => getComputedStyle(el).color') == headline_color
    page.screenshot(path=str(output / f'regulatory-feed-{width}.png'))
    regulatory.click()
    assert headline.evaluate('el => getComputedStyle(el).color') == headline_color
    assert tags.all_text_contents().count('监管') == 1
    frontline = columns.get_by_role('button', name='一线')
    frontline.click()
    assert page.evaluate('lastFeedParams.column') == 'frontline'
    assert selected.all_text_contents() == ['一线']
    assert headline.evaluate('el => getComputedStyle(el).color') == headline_color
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
    assert not page.locator('#pulseHighlightsCard').is_visible()
    assert not page.locator('#pulseSignalList .content-title').count()
    frontline.click()
    assert selected.all_text_contents() == ['一线']
    assert page.evaluate("!('page' in lastFeedParams) && !lastFeedParams.cursor && !('label' in lastFeedParams)")
    frontline.click()
    assert selected.count() == 0
    page.locator("#pulseSignalList .content-title").wait_for()
    page.evaluate("openTagPage('empty')")
    panel = page.locator('#contentBody')
    panel.get_by_text('该标签下暂无可见内容。', exact=True).wait_for()
    assert '无匹配时不应显示概况' not in panel.inner_text()
    assert '一线' in panel.inner_text()
    page.evaluate("""() => {
      window.tagCalls=0;
      window.beforeTagRequest=mobileApi.request;
      mobileApi.request=async(path,options)=>{
        if(path==='/tags/test/feed')return {data:{items:[{id:'test',title:options.params.column || '全部文章'}]}};
        if(path==='/tags/test/summary'){
          tagCalls++;
          if(tagCalls===1)throw Error('offline');
          return {status:'normal',data:{blocks:[{type:'paragraph',text:'合成标签概况'}]}};
        }
        return beforeTagRequest(path,options);
      };
      return openTagPage('test');
    }""")
    panel.get_by_text('全部文章', exact=True).wait_for()
    panel.get_by_role('button', name='临床', exact=True).click()
    panel.get_by_text('合成标签概况', exact=True).wait_for()
    panel.get_by_role('button', name='科研', exact=True).click()
    panel.get_by_text('research', exact=True).wait_for()
    panel.get_by_text('合成标签概况', exact=True).wait_for()
    assert page.evaluate("tagCalls") == 2
    page.evaluate("mobileApi.request=beforeTagRequest; void 0")
    page.evaluate('closeContentPanel()')

    page.locator('#nav-profile').click()
    page.get_by_role("button", name="任务记录", exact=True).click()
    page.get_by_text("事件范围：2026-12-01 至 2026-12-10（北京时间，含首尾日期）").wait_for()
    assert "2026-12-09 16:10（北京时间）" in page.locator("#contentBody").inner_text()
    assert "T00:00" not in page.locator("#contentBody").inner_text()
    page.evaluate("closeContentPanel()")

    page.locator('#nav-pulse').click()
    page.locator("#pulseSignalList .brief-card-meta").click()
    page.locator(".reader-article").wait_for()
    assert page.locator('.content-paragraph .article-footnote').count() == 1
    page.get_by_role('button', name='查看来源 1', exact=True).click()
    assert page.locator('#citation-1').get_attribute('open') is not None
    page.locator('#articleActionBar').get_by_role('button', name='有用', exact=True).click()
    assert page.locator('#articleActionBar').get_by_role('button', name='有用').get_attribute('aria-pressed') == 'true'
    page.locator('#articleActionBar').get_by_role('button', name='收藏', exact=True).click()
    page.locator('#articleActionBar').get_by_role('button', name='已收藏', exact=True).wait_for()
    page.screenshot(path=str(output / f'detail-{width}.png'))
    page.evaluate("$('contentBody').scrollTop=300;openLayer('provBackdrop')")
    assert page.evaluate("bioBack()")
    assert page.locator("#contentOverlay").is_visible()
    assert not page.locator("#provBackdrop").is_visible()
    assert page.evaluate("$('contentBody').scrollTop") == 300
    page.evaluate("bioBack()")
    assert not page.locator("#contentOverlay").is_visible()
    page.locator('#nav-profile').click()
    for name in ('我的收藏', '浏览历史'):
        page.get_by_role('button', name=name, exact=True).click()
        page.locator('#contentBody').get_by_role('button', name='测试文章：长标题与监管进展', exact=True).wait_for()
        if name == '我的收藏':
            page.locator('#contentBody .feed-article-button').click()
            page.get_by_role('button', name='已收藏', exact=True).click()
            page.get_by_role('button', name='← 返回', exact=True).click()
            page.get_by_text('还没有收藏的资讯。').wait_for()
        page.evaluate('bioBack()')
    page.locator('#nav-pulse').click()
    assert page.locator('.situation-banner').count() == 4
    page.locator('#pulseRefresh').click()
    page.locator('#pulseHighlights .pulse-highlight').wait_for()

def verify_keyword_search(page, output):
    page.evaluate(FIXTURES)
    page.evaluate("""() => {
      const request = mobileApi.request;
      mobileApi.request = async (path, options = {}) => {
        const params = options.params || {};
        if(path === '/objects/search') return {data:{items:params.q === '百利天恒'
          ? [{tag_id:'company:test',name:'百利天恒'}] : [{tag_id:'target:glp1',name:'GLP-1 靶点'}]}};
        if(path !== '/search') return request(path, options);
        if(params.q === '百利天恒') return {data:{items:params.scope === 'local' ? [
          {kind:'brief',id:'layout-test',title:'百利天恒发布研发进展',summary:'测试快讯摘要'},
          {kind:'topic_report',id:'report-test',title:'百利天恒研发管线与临床进展专题报告：多项研究的最新动态'},
          {kind:'card',id:'card-test',title:'百利天恒相关资料'}
        ] : []}};
        if(params.scope === 'local') return {data:{items:[{kind:'card',id:'local-1',title:'GLP-1 本地卡片'}]}};
        if(params.scope === 'archive') return {data:{items:[{kind:'archive',id:'version-1',
          title:'GLP-1 历史原件',source_url:'https://example.test/original'}]}};
        throw Error('Upstream search unavailable');
      };
      switchTab('pulse');
    }""")
    page.locator(".pulse-search-row .search-pill").click()
    page.locator("#searchInput").fill("GLP-1")
    page.locator("#searchInput").press("Enter")
    page.get_by_role("heading", name="直达对象").wait_for()
    page.get_by_text("GLP-1 本地卡片", exact=True).wait_for()
    page.get_by_text("上游搜索暂不可用。").wait_for()
    page.get_by_role("button", name="历史原件", exact=True).click()
    page.get_by_text("GLP-1 历史原件", exact=True).wait_for()
    assert page.get_by_role("link", name="查看原件 ↗").get_attribute("href") == "https://example.test/original"
    page.get_by_role("button", name="带着这个关键词去问雷达").click()
    assert page.locator("#aiInput").input_value() == "GLP-1"
    page.evaluate("switchTab('pulse')")
    page.locator(".pulse-search-row .search-pill").click()
    assert page.locator(".search-landing").first.get_by_role("button", name="GLP-1", exact=True).is_visible()
    assert not page.locator('#searchScopes').is_visible()
    page.screenshot(path=str(output / 'search-landing.png'))
    page.get_by_role("button", name="换一批", exact=True).click()
    page.get_by_role("button", name="FDA审评", exact=True).wait_for()
    page.locator(".search-landing").first.get_by_role("button", name="清空", exact=True).click()
    page.get_by_text("暂无搜索历史", exact=True).wait_for()
    page.locator('#searchInput').fill('百利天恒')
    page.locator('#searchInput').press('Enter')
    titles = page.locator('.search-entry button.content-title')
    titles.first.wait_for()
    assert titles.count() == 2
    page.locator('.tap-ripple').first.wait_for(state='detached')
    page.screenshot(path=str(output / 'search-results.png'))
    assert titles.evaluate_all('''els => els.every(el => {
      const style = getComputedStyle(el);
      return style.appearance === 'none' && style.borderTopWidth === '0px'
        && style.backgroundColor === 'rgba(0, 0, 0, 0)' && style.textAlign === 'left'
        && el.scrollWidth <= el.clientWidth && el.scrollHeight <= el.clientHeight + 1;
    })''')
    page.evaluate('window.originalOpen = openGeneratedArticle; window.openGeneratedArticle = (id, report) => {window.openedResult = [id, report]}')
    try:
        for index, expected in enumerate([['layout-test', False], ['report-test', True]]):
            titles.nth(index).click()
            assert page.evaluate('window.openedResult') == expected
    finally:
        page.evaluate('window.openGeneratedArticle = window.originalOpen; delete window.originalOpen; delete window.openedResult; closeSearch()')


def verify_search_retry_and_pagination(page):
    result = page.evaluate("""async () => {
      const original = mobileApi.request;
      const calls = {objects:0, local:0, offsets:[]};
      let finishPage;
      const duplicate = {id:'same', kind:'card', title:'重复卡片'};
      mobileApi.request = async (path, options={}) => {
        if (path==='/objects/search') {
          if (++calls.objects===1) throw Error('offline');
          return {data:{items:[]}};
        }
        if (path!=='/search') return original(path,options);
        if (options.params.scope==='local') {
          if (++calls.local===1) throw Error('offline');
          return {data:{items:[duplicate]}};
        }
        calls.offsets.push(options.params.offset);
        if (!options.params.offset) return {data:{items:[duplicate], has_more:true}};
        return new Promise(resolve => {
          finishPage = () => resolve({data:{items:[duplicate,{id:'other',title:'第二页'}]}});
        });
      };
      try {
        openSearch();
        $('searchInput').value='ADC';
        await submitSearch(null, 'cards');
        const target=$('searchResults'), tail=target.querySelector('list-tail');
        const loading=tail.load();
        const retries=target.querySelectorAll('.notice button');
        retries.forEach(button=>button.click());
        await Promise.resolve();
        const preserved=tail.isConnected;
        finishPage();
        await loading;
        return {calls, preserved, titles:[...target.querySelectorAll('.search-entry .content-title')].map(el=>el.textContent)};
      } finally {
        mobileApi.request=original;
        closeSearch();
      }
    }""")
    assert result["calls"] == {"objects": 2, "local": 2, "offsets": [0, 20]}, result
    assert result["preserved"] and result["titles"] == ["重复卡片", "第二页"], result


def verify_home_evidence(page):
    page.evaluate("""async () => {
      switchTab('pulse');
      window.oldRequest = mobileApi.request;
      window.moreCalls = 0;
      const item={id:'evidence', title:'证据测试', published_at:'2026-12-09', column_code:'pharmacy',
        citations:[{id:'c1', card_id:'s', label:'测试来源'}],
        evidence_sections:[{title:'与原件不一致',lines:Array(32).fill('原句对照')},{title:'段落溯源',lines:['W1 [出处未核实]']}],
        blocks:[{type:'paragraph',text:'纯净正文。',citation_ids:['c1']},
          {type:'paragraph',text:'**受理号** CXSL2601370，__注册分类__ 3.3。<img src=x>'},
          {type:'paragraph',text:'这是未分段的原始正文。'.repeat(34)}]};
      mobileApi.request=async(path,{params}={})=>{
        if(path==='/feed'){
          window.lastFeedParams=params;
          if(params.cursor && ++window.moreCalls===1) throw new Error('offline');
          const items = params.cursor ? [item,{...item,id:'last',title:'追加的快讯'}] :
            [item,...Array.from({length:19},(_,i)=>({...item,id:'article'+i,title:'第一批快讯 '+i}))];
          return {data:{items, available_labels:['中药'], next_cursor:params.cursor?null:'opaque'}};
        }
        if(path==='/articles/evidence')return {data:item};
        if(path==='/articles/another')return {data:{...item,id:'another',title:'另一篇快讯',citations:[]}};
        if(path==='/docs/another/related')return {data:{items:[item]}};
        return {data:{items:[]}};
      };
      selectFeedColumn('pharmacy');
      await renderGeneratedFeed();
    }""")
    assert page.locator('#pulseColumns .chip-filter').all_text_contents()==['中药']
    rows = page.locator('#pulseSignalList .feed-article')
    assert rows.count() == 20
    page.evaluate("appBody.scrollTop=appBody.scrollHeight")
    page.get_by_text('加载失败，点击重试',exact=True).click()
    page.get_by_text('追加的快讯',exact=True).first.wait_for()
    assert page.evaluate("lastFeedParams.cursor==='opaque' && lastFeedParams.column==='pharmacy' && !('page' in lastFeedParams)")
    assert rows.count() == 21 and page.evaluate("appBody.scrollTop>0 && moreCalls===2")
    assert page.locator('#pulseSignalList list-tail').inner_text() == '已全部加载'
    feed_scroll = page.locator('#appBody').evaluate('el => el.scrollTop')
    page.evaluate("openGeneratedArticle('evidence')")
    assert page.locator('#contentBody .content-paragraph').first.inner_text()=='纯净正文。'
    prose = page.locator('.reader-article .content-paragraph')
    assert prose.locator('strong').all_text_contents() == ['受理号', '注册分类']
    assert '3.3。<img src=x>' in prose.nth(1).inner_text() and not prose.locator('img').count()
    assert prose.count() > 3 and ''.join(prose.all_text_contents()[2:]) == '这是未分段的原始正文。' * 34
    evidence = page.locator('dialog.brief-evidence')
    assert not page.locator('#contentBody').get_by_text('查看证据', exact=True).count()
    assert page.locator('.reader-article > h2:first-child').inner_text() == '证据测试'
    trigger = page.locator('#contentHeaderActions').get_by_role('button', name='查看证据', exact=True)
    assert trigger.inner_text() == '' and trigger.locator('svg').count() == 1
    trigger.click()
    assert 'W1 [出处未核实]' in evidence.inner_text()
    assert evidence.evaluate('el => el.scrollHeight > el.clientHeight && el.scrollTop === 0')
    assert not evidence.evaluate("el => el.matches(':modal')")
    assert not evidence.get_by_role('button', name='关闭').count()
    evidence.locator('summary').click()
    assert evidence.is_visible() and evidence.locator('details[open]').count()
    assert evidence.evaluate('el => el.scrollTop > 0')
    page.locator('.brief-evidence-layer').click(position={'x': 4, 'y': 4})
    assert not evidence.count() and trigger.is_visible()
    article_scroll = page.locator('#contentBody').evaluate('el => { el.scrollTop=90; return el.scrollTop; }')
    trigger.click()
    assert evidence.is_visible() and evidence.evaluate('el => el.scrollTop === 0')
    evidence.evaluate('el => el.scrollTop = el.scrollHeight')
    page.keyboard.press('Escape')
    assert not evidence.count() and trigger.is_visible()
    assert page.locator('#contentBody').evaluate('el => el.scrollTop') == article_scroll
    trigger.click()
    assert evidence.evaluate('el => el.scrollTop === 0')
    evidence.evaluate('el => el.scrollTop = el.scrollHeight')
    assert page.evaluate('window.bioBack()') and not evidence.count() and trigger.is_visible()
    assert page.evaluate('window.bioBack()')
    assert rows.count() == 21 and page.evaluate("lastFeedParams.cursor==='opaque'")
    assert page.locator('#appBody').evaluate('el => el.scrollTop') == feed_scroll
    page.evaluate("Object.defineProperty(mobileApi,'readerActions',{get:()=>true,configurable:true});void 0")
    page.evaluate("openGeneratedArticle('another')")
    related = page.locator('#contentBody .article-related')
    assert related.locator('h3').inner_text() == '同栏目快讯'
    assert related.evaluate("""el => {
      const style = getComputedStyle(el);
      const article = el.closest('.reader-article').getBoundingClientRect();
      const line = el.getBoundingClientRect();
      return style.borderTopStyle === 'solid' && style.borderTopWidth === '2px' &&
        Math.abs(line.left - article.left) < 1 && Math.abs(line.right - article.right) < 1;
    }""")
    trigger.click()
    assert evidence.evaluate('el => el.scrollTop === 0')
    page.evaluate('window.bioBack()')
    page.evaluate("mobileApi.request=window.oldRequest; selectFeedColumn('')")
    page.reload()


def verify_image_limits(page):
    page.reload()
    page.evaluate("""() => {
      openContentPanel('多图测试', {refreshOnClose:false});
      window.imageSignals=[];
      mobileApi.linkedImageUrl=()=>null;
      mobileApi.request=(path,{signal})=>new Promise((resolve,reject)=>{
        imageSignals.push(signal);
        signal.addEventListener('abort',()=>reject(Error('closed')), {once:true});
      });
      const grid=node('div');
      grid.style.cssText='display:grid;grid-template-columns:repeat(6,1fr)';
      for (let i=0;i<36;i++) {
        const slot=Object.assign(node('article-cover'),{handle:'m-'+(i+1),caption:'封面'});
        slot.style.height='30px';
        grid.append(slot);
      }
      $('contentBody').replaceChildren(grid);
    }""")
    page.wait_for_function("imageSignals.length===2 && waitingImages.size===34")
    page.evaluate("closeContentPanel()")
    page.wait_for_function("activeImages===0 && waitingImages.size===0")
    assert page.evaluate("imageSignals.length===2 && imageSignals.every(s=>s.aborted)")
    page.evaluate("""async () => {
      openContentPanel('打印测试',{refreshOnClose:false});
      const root=$('contentBody');
      let count=0, peak=0, completed=0;
      for(let i=0;i<7;i++){
        const slot=node('article-cover','','');
        slot.loadChart=async()=>{
          peak=Math.max(peak,++count);
          await new Promise(resolve=>setTimeout(resolve,15));
          count--;
          slot.textContent='已生成图表'+(++completed);
        };
        const figure=node('figure','',slot);
        figure.style.minHeight='800px';
        root.append(figure);
      }
      const html=await ReportPdf.buildDocument('打印测试',root);
      if(peak!==2 || completed!==7 || !html.includes('已生成图表7')) throw Error('打印未补齐图表');
      closeContentPanel();
    }""")


def verify_pinned_topic(page):
    page.reload()
    page.evaluate(FIXTURES)
    page.evaluate("""() => {
      Object.defineProperty(mobileApi, 'hostedTopics', {get:()=>true});
      const original = mobileApi.request;
      const seqs = Array.from({length:36}, (_,i)=>9649-i);
      const multi = {topic_id:'multi_target', title:'多靶标前沿追踪', visibility:'public',
        result:{answer_blocks:[]}, main_card_seqs:seqs, related_articles:{
          items:seqs.map((seq,i)=>({id:'card-'+seq, title:'关联文章 '+seq, upstream_seq:seq,
            cover_media:i===0 ? {kind:'data_chart',image_url:'/custom-topics/charts/'+'a'.repeat(64)+'.png',
              image_proof:'signed'} : i===1 ? {kind:'original_media',handle:'m-12'} :
              i===35 ? {kind:'original_media',handle:'m-36'} : null})),
          next_offset:null}};
      window.topicImages=[];
      window.directoryCalls=[];
      mobileApi.linkedImageUrl=()=>null;
      mobileApi.request = (path, options) => {
        if (['/topics','/custom-topics','/topic-directory'].includes(path)) directoryCalls.push(path);
        if (path==='/topic-directory') return new Promise(resolve => {
          window.directorySignal=options.signal;
          window.showDirectory = (offline=false) => resolve({data:{
            official_topics:[pinnedMultiTarget,{topic_id:'rare', label:'罕见病监管动态'}],
            tracking_unavailable:offline,
            tracking_topics:offline ? [] : [{topic_id:'adc_global',title:'ADC',hosted:true}]
          }});
        });
        if (path==='/custom-topics/multi_target' && options.params.article_offset===0) return Promise.resolve({data:multi});
        if (path==='/media/m-36') {
          window.lastCoverSignal=options.signal;
          return new Promise((resolve,reject)=>options.signal.addEventListener('abort',()=>reject(Error('cancelled'))));
        }
        if (path==='/media/m-12' || (path.startsWith('/custom-topics/charts/') && options.params.proof==='signed')) {
          window.topicImages.push(path);
          return Promise.resolve('data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII=');
        }
        return original(path, options);
      };
      state.topicView='recommended'; state.topic='';
      switchTab('topics');
    }""")
    directory = page.locator('#reportList .official-list strong')
    pinned = page.locator('#reportList [data-topic="multi_target"]')
    assert page.evaluate('directoryCalls') == ['/topic-directory']
    assert directory.all_text_contents() == ['多靶标前沿追踪']
    top = pinned.bounding_box()['y']
    pinned.click()
    cards = page.locator('#contentBody .feed-article-button')
    cards.first.wait_for()
    assert cards.count() == 36
    assert cards.first.get_attribute('aria-label') == '关联文章 9649'
    page.locator('#contentBody .article-cover img').nth(1).wait_for()
    assert page.locator('#contentBody .article-cover img').count() == 2
    assert page.evaluate('topicImages.length') == 2
    assert not page.get_by_text('查看已发布的关联文章', exact=True).count()
    assert page.evaluate("!window.lastCoverSignal")
    cards.last.scroll_into_view_if_needed()
    page.wait_for_function("() => !!window.lastCoverSignal")
    page.evaluate('closeContentPanel()')
    assert page.evaluate("lastCoverSignal.aborted")
    assert page.evaluate('directoryCalls') == ['/topic-directory']
    page.evaluate('showDirectory(true)')
    assert directory.all_text_contents() == ['多靶标前沿追踪', '罕见病监管动态']
    assert pinned.bounding_box()['y'] == top
    page.locator('#reportList .notice').filter(has_text='雷达追踪暂不可用').locator('button').click()
    page.evaluate('showDirectory()')
    assert directory.all_text_contents() == ['多靶标前沿追踪', '罕见病监管动态', 'ADC']
    assert pinned.bounding_box()['y'] == top
    page.evaluate("renderReports(); void 0")
    page.evaluate("switchTab('pulse')")
    assert page.evaluate('directorySignal.aborted')
    page.evaluate("showDirectory(); switchTab('topics')")
    assert directory.all_text_contents() == ['多靶标前沿追踪']
    page.evaluate("showDirectory()")
    page.evaluate("""() => {
      const request = mobileApi.request;
      mobileApi.request = async (path, options) => {
        if (path.startsWith('/custom-topics/')) throw Object.assign(Error('上游暂不可用'), {httpStatus:502});
        return request(path, options);
      };
    }""")
    pinned.click()
    cards.first.wait_for()
    assert page.evaluate('lastFeedParams.topic_id') == 'multi_target'
    page.evaluate("closeContentPanel()")
    page.evaluate("openHostedTopic('app-16','我的专题')")
    assert '上游暂不可用' in page.locator('#contentBody .notice').inner_text()
    assert not cards.count()
    page.evaluate("closeContentPanel()")
    page.evaluate("""async () => {
      mobileApi.request = async () => ({data:{visibility:'public', result:{body:'已有专报正文'},
        related_articles:{items:[{id:'associated',title:'专报的关联文章'}],next_offset:null}}});
      await openHostedTopic('multi_target','多靶标前沿追踪');
    }""")
    assert '已有专报正文' in page.locator('#contentBody .radar-brief').inner_text()
    assert not cards.count()
    page.get_by_text('查看已发布的关联文章', exact=True).click()
    assert cards.first.get_attribute('aria-label') == '专报的关联文章'
    page.evaluate("closeContentPanel()")
    page.evaluate("""async () => {
      window.directoryOffsets=[];
      mobileApi.request=async(path,options)=>{
        if(path!=='/topic-directory') throw Error('unexpected '+path);
        const offset=options.params.offset;
        directoryOffsets.push(offset);
        if(offset===0) return {data:{live_topics:[],next_offset:8}};
        if(offset===8) return {data:{live_topics:[],next_offset:16}};
        return {data:{live_topics:[{topic_id:'later', latest_report:{title:'后续推荐专题'}}]}};
      };
      await renderReports();
      const tail=$('reportList').querySelector('list-tail');
      await tail.load();
      await tail.load();
    }""")
    assert page.evaluate('directoryOffsets') == [0, 8, 16]
    assert page.locator('#reportList .recommended-title').inner_text() == '后续推荐专题'


def verify_topic_polling(page):
    page.reload()
    page.evaluate(FIXTURES)
    page.evaluate("""() => {
      Object.defineProperties(mobileApi, {hostedTopics:{get:()=>true},accountId:{get:()=>'poll'}});
      const request = mobileApi.request;
      window.topicCalls = {directory:0, hosted:0, failed:0, running:0, done:0, missing:0, linked:0};
      mobileApi.request = async (path, options) => {
        if (path==='/custom-topics' && !options?.params?.preview) throw Error('应请求列表预览');
        if (path === '/topics') {
          topicCalls.directory++;
          return {data:{live_topics:[{topic_id:'topic-a',title:'本地专题',latest_job:{status:'queued'}}]}};
        }
        if (path === '/custom-topics') {
          topicCalls.hosted++;
          return {data:{items:[],job_ids:Array.from({length:30},(_,i)=>String(i+51))}};
        }
        if (path === '/custom-topics/job-previews') {
          const ids=options.body.job_ids;
          window.batches.push(ids);
          return {data:{items:ids.map(job_id=>{
            if(job_id==='51'){topicCalls.failed++;return {job_id,status:'failed',title:'已失败'};}
            if(job_id==='52'){topicCalls.running++;return {job_id,status:topicCalls.running===1?'queued':'running',title:'进行中'};}
            if(job_id==='53'){topicCalls.done++;return {job_id,status:'succeeded',result:{title:'已完成',summary:'一次性专报摘要'}};}
            if(job_id==='54'){topicCalls.missing++;return {job_id,status:'cancelled'};}
            if(job_id==='55'){topicCalls.linked++;return {job_id,status:'succeeded',topic_id:'app-55',result:{summary:'周期专题摘要'}};}
            return {job_id,status:'failed',title:'历史任务'+job_id};
          })}};
        }
        return request(path, options);
      };
      window.batches=[];
      state.topicView='mine'; state.topic=''; switchTab('topics');
    }""")
    page.locator('#reportList [data-job-id="52"]').wait_for(timeout=3000)
    expected = dict(directory=1, hosted=1, failed=1, running=1, done=1, missing=1, linked=1)
    assert page.evaluate("topicCalls") == expected
    summaries = page.locator('#reportList .topic-reader-card .content-preview')
    assert summaries.all_text_contents() == ['一次性专报摘要', '周期专题摘要']
    task = page.locator('#reportList [data-job-id="52"]')
    assert '排队中' in task.inner_text()
    page.evaluate("document.dispatchEvent(new Event('visibilitychange'))")
    task.get_by_text('正在生成').wait_for(timeout=2000)
    assert summaries.all_text_contents() == ['一次性专报摘要', '周期专题摘要']
    expected.update(directory=2, running=2)
    assert page.evaluate("topicCalls") == expected
    assert page.evaluate("batches") == [['51','52','53','54','55'], ['52']]
    page.get_by_text('加载更多调研记录', exact=True).click()
    page.get_by_text('历史任务60', exact=True).wait_for(timeout=2500)
    assert page.evaluate("batches[2]") == ['56','57','58','59','60']
    page.evaluate("switchTab('pulse'); document.dispatchEvent(new Event('visibilitychange'))")
    assert page.evaluate("topicCalls") == expected
    page.evaluate("""async () => {
      const original=mobileApi.request, schedule=window.setTimeout, clock=Date.now;
      const target=document.createElement('section'), controller=new AbortController();
      document.body.append(target);
      let tick, stop, now=0, directory=0, batches=0;
      const delays=[];
      try {
        Date.now=()=>now;
        window.setTimeout=(callback,ms,...args)=>{
          if(callback.name!=='tick') return schedule(callback,ms,...args);
          tick=callback; delays.push(ms);
        };
        mobileApi.request=async path=>{
          if(path==='/custom-topics'){
            if(++directory===2) throw Error('directory offline');
            return {data:{items:[{topic_id:'app-90',owner_user_id:'poll',visibility:'private',title:'已有专题'}],job_ids:['91']}};
          }
          if(path!=='/custom-topics/job-previews') throw Error(path);
          if(++batches===1 || batches===4) throw Error('batch offline');
          if(batches===3) return {data:{items:[{job_id:'91',unavailable:true}]}};
          return {data:{items:[{job_id:'91',status:'running',title:'正在调研'}]}};
        };
        stop=mountHostedTopics(target,state.serials.get('topics'),controller.signal);
        await new Promise(resolve=>schedule(resolve,0));
        if(!target.innerText.includes('已有专题') || !target.innerText.includes('暂不可用')) throw Error('首次进度失败清空专题');
        for(let i=0;i<4;i++){
          await tick();
          if(!target.innerText.includes('已有专题') || !target.innerText.includes('正在调研')) throw Error('进度失败丢失已有卡片');
        }
        if(directory!==1 || delays.join()!=='10000,5000,10000,20000,5000') throw Error('重试间隔异常 '+delays);
        now=61000;
        await tick();
        if(directory!==2 || !target.innerText.includes('已有专题') || !target.innerText.includes('暂未更新')) throw Error('目录刷新失败丢失卡片');
        await tick();
        if(directory!==3 || target.innerText.includes('暂未更新')) throw Error('目录未恢复');
        stop();
        await tick();
        if(batches!==7) throw Error('离开专题后继续轮询');
      } finally {
        stop?.(); controller.abort(); target.remove();
        mobileApi.request=original; window.setTimeout=schedule; Date.now=clock;
      }
    }""")


def verify_hosted_topics(page, output):
    page.reload()
    page.evaluate(FIXTURES)
    page.evaluate("""() => {
      Object.defineProperties(mobileApi, {
        hostedTopics:{get:()=>true},accountId:{get:()=>'a'}
      });
      const original=mobileApi.request;
      window.cancelled=[];
      window.sent=[];
      const shared={topic_id:'adc_global',title:'ADC 追踪',visibility:'public',main_card_seqs:[7,8]};
      const own={topic_id:'app-16',title:'江苏省 ADC 进展',visibility:'private',owner_user_id:'a',trigger:{period:'daily'}};
      mobileApi.request=async (path,options={})=>{
        if(path==='/custom-topics' && options.body){
          sent.push(options.body);
          throw Error('网络中断');
        }
        if(path==='/topic-directory')return {data:{official_topics:[pinnedMultiTarget],tracking_topics:[{...shared,hosted:true}]}};
        if(path==='/custom-topics')return {data:{items:[shared,...(cancelled.includes('app-16')?[]:[own]),
          {...own,title:'他人专题',topic_id:'app-17',owner_user_id:'b'}],job_ids:cancelled.includes('22')?[]:['22']}};
        if(path==='/custom-topics/adc_global')return {data:shared};
        if(path==='/custom-topics/job-previews')return {data:{items:[{job_id:'22',status:'running',
          title:'中国药科大学参与的临床试验和新药进展',progress:{message:'正在核对证据'}}]}};
        if(path.endsWith('/cancel')){
          cancelled.push(path.split('/')[3]);
          return {data:{status:'cancelled'}};
        }
        return original(path,options);
      };
      mobileApi.writeLocal(hostedJobKey(),[]);
      state.topicView='recommended';state.topic='';
      switchTab('topics');renderReaderTopics();
    }""")
    box = page.locator('#reportList')
    box.get_by_text('ADC 追踪', exact=True).click()
    assert box.locator('.hosted-cancel').count() == 0
    page.locator('#contentBody .feed-article').first.wait_for()
    assert page.evaluate("lastFeedParams.topic_id") == 'adc_global'
    assert '暂未发布专报正文' not in page.locator('#contentBody').inner_text()
    page.evaluate("closeContentPanel()")
    box.get_by_text('我的定制专题',exact=True).click()
    box.get_by_text('每天更新',exact=True).wait_for()
    assert '他人专题' not in box.inner_text()
    assert box.get_by_text('删除专题',exact=True).count() == 1
    assert box.locator('.research-title').inner_text() == '中国药科大学参与的临床试验和新药进展'
    assert '深度调研中，可能需要 10–30 分钟' in box.inner_text()
    assert '任务 #' not in box.inner_text()
    assert '正在核对证据' not in box.inner_text()
    assert box.locator('.research-wait .thinking-dots').count() == 1
    assert box.locator('.research-wait').evaluate('n=>n.scrollWidth<=n.clientWidth')
    page.screenshot(path=str(output/'hosted-topics.png'))
    delete = box.get_by_text('删除专题', exact=True)
    confirm = page.get_by_role('dialog', name='是否确认删除？', exact=True)
    delete.click()
    assert confirm.locator('button').all_text_contents() == ['否', '是']
    assert confirm.text_content() == '是否确认删除？否是'
    page.screenshot(path=str(output / 'topic-delete-confirm.png'))
    confirm.get_by_role('button', name='否').click()
    confirm.wait_for(state='detached')
    delete.click()
    assert page.evaluate('bioBack()')
    confirm.wait_for(state='detached')
    delete.click()
    page.mouse.click(8, 8)
    confirm.wait_for(state='detached')
    assert page.evaluate('cancelled.length') == 0
    page.once('dialog', lambda d: d.accept())
    box.get_by_text('取消生成', exact=True).click()
    box.get_by_text('取消生成', exact=True).wait_for(state='detached')
    delete.click()
    confirm.get_by_role('button', name='是').click()
    delete.wait_for(state='detached')
    assert page.evaluate('cancelled') == ['22','app-16']
    assert not box.locator('.research-wait').count()
    page.evaluate("mobileApi.writeLocal(profileKey('affiliations'), ['中国药科大学','XX医药有限公司'])")
    page.evaluate("openHostedTopicComposer('测试')")
    choose(page, page.locator('#hostedPeriod'), 'daily')
    submit = page.get_by_role('button',name='提交定制',exact=True)
    submit.click()
    submit.click()
    choose(page, page.locator('#hostedPeriod'), 'once')
    submit.click()
    first, retry, once = page.evaluate('sent')
    assert first == retry and first['period']=='daily' and first['mode']=='track'
    assert first['user_affiliations'] == ['中国药科大学','XX医药有限公司']
    assert once['mode']=='once' and 'period' not in once and first['request_id']!=once['request_id']
    page.evaluate("""() => {
      const previous = mobileApi.request;
      mobileApi.request = async (path, options) => {
        if(path==='/custom-topics' && options?.body) return {data:{job_id:'39'}};
        if(path==='/custom-topics/job-previews') return {data:{items:[{job_id:'39',status:'queued',...window.job39}]}};
        return previous(path, options);
      };
    }""")
    page.locator('#hostedTopicQuery').fill('中国药科大学参与的临床试验和新药现在走到哪一步了？')
    submit.click()
    box.locator('.research-title').wait_for(timeout=5000)
    assert box.locator('.research-title').inner_text() == '中国药科大学参与的临床试验和新药进展'
    assert '任务 #39' not in box.inner_text()
    page.evaluate("window.job39={status:'failed',error:'生成失败'};renderReports()")
    box.get_by_text('生成失败', exact=True).wait_for()
    assert not box.locator('.research-wait').count()
    assert '中国药科大学参与的临床试验和新药进展' in box.inner_text()
    page.evaluate("window.job39={status:'succeeded'};renderReports()")
    waiting = box.locator('[data-job-id="39"]')
    waiting.get_by_text('状态待更新').wait_for()
    assert '可阅读' not in waiting.inner_text()
    page.evaluate("window.job39.result={title:'中国药科大学新药进展专报'}")
    waiting.get_by_role('button', name='重试', exact=True).click()
    box.get_by_text('中国药科大学新药进展专报',exact=True).wait_for()
    assert not box.locator('.research-wait').count()
    report_card = box.locator('[data-job-id="39"]')
    assert '深度调研' in report_card.locator('.topic-card-meta').inner_text()
    assert '可阅读' in report_card.locator('.topic-card-meta').inner_text()
    assert report_card.get_by_role('button', name='阅读专题', exact=True).count() == 1
    page.evaluate("""() => {
      const previous=mobileApi.request;
      window.jobPolls={45:0,47:0};
      window.topicDetailCalls=0;
      window.chartLoads=0;
      window.dismissed=[];
      const chartPath='/custom-topics/charts/' + '9'.repeat(64) + '.png';
      window.chartPath=chartPath;
      const ownTopic={topic_id:'app-16',title:'江苏省 ADC 进展',visibility:'private',
        owner_user_id:'a',trigger:{period:'daily'}};
      mobileApi.request=async(path,options={})=>{
        if(path==='/custom-topics' && !options.body) return {data:{items:[ownTopic],
          job_ids:dismissed.includes('45')?['47']:['45','47']}};
        if(path==='/custom-topics/jobs/45/dismiss'){
          dismissed.push('45');
          return {data:{job_id:'45',status:'dismissed'}};
        }
        if(path==='/custom-topics/job-previews')return {data:{items:options.body.job_ids.map(job_id=>{
          if (job_id==='39') return {job_id,...window.job39};
          window.jobPolls[job_id]++;
          return job_id==='45'?{job_id,status:'failed',error:'资料不足，生成失败'}:
            {job_id,status:'succeeded',topic_id:'app-47',title:'专题图文专报'};
        })}};
        if(path==='/custom-topics/app-47'){
          window.topicDetailCalls++;
          return {data:{topic_id:'app-47',title:'专题图文专报',visibility:'private',owner_user_id:'a',
            trigger:{on_new_card:false,period:null},result:{
              answer_blocks:[
                {type:'paragraph',heading:'核心判断',text:'结论[F1]',citation_ids:['F1']},
                {type:'figure',title:'管线对比',caption:'图注',image_url:chartPath,
                  image_proof:'9999999999.' + 'a'.repeat(64),citation_ids:['F1']},
                {type:'table',caption:'项目表',columns:['企业','阶段'],rows:[['甲企业','临床 III 期']]}
              ],
              citations:[{id:'F1',label:'公开资料'}],
              charts:[{sha256:'9'.repeat(64),title:'管线对比'}]
            }}};
        }
        if(path===chartPath){
          window.chartLoads++;
          return 'data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+j4MsAAAAASUVORK5CYII=';
        }
        return previous(path,options);
      };
      state.topicView='mine';state.topic='';renderReports();
    }""")
    topic_card = box.locator('[data-topic-id="app-47"]')
    topic_card.get_by_role('button', name='专题图文专报', exact=True).wait_for(timeout=5000)
    failed_card = box.locator('[data-job-id="45"]')
    assert '资料不足，生成失败' in failed_card.inner_text()
    assert not failed_card.locator('.research-wait').count()
    assert failed_card.get_by_role('button', name='重新提交', exact=True).count() == 1
    assert page.evaluate('jobPolls') == {'45':1,'47':1}
    page.wait_for_timeout(5400)
    assert page.evaluate('jobPolls') == {'45':1,'47':1}
    assert page.evaluate('topicDetailCalls') == 0
    failed_card.get_by_role('button', name='移除记录', exact=True).click()
    failed_card.wait_for(state='detached')
    assert page.evaluate('dismissed') == ['45']
    topic_card.get_by_role('button', name='专题图文专报', exact=True).click()
    page.locator('.radar-brief .report-paragraph').wait_for()
    page.wait_for_function('window.chartLoads===1 && document.querySelector(".report-chart img")?.naturalWidth>0')
    assert page.evaluate('topicDetailCalls') == 1 and page.evaluate('chartLoads') == 1
    assert page.locator('.radar-brief .report-paragraph').inner_text().startswith('结论')
    assert page.locator('.radar-brief .report-paragraph .cite-source').inner_text() == '[F1]'
    assert page.locator('.radar-brief .report-chart figcaption').inner_text() == '管线对比'
    assert page.locator('.radar-brief .report-chart .chart-caption').inner_text() == '图注'
    assert page.locator('.radar-brief .table-scroll caption').inner_text() == '项目表'
    assert page.locator('.radar-brief .table-scroll th').all_text_contents() == ['企业','阶段']
    assert '甲企业' in page.locator('.radar-brief .table-scroll td').first.inner_text()
    order = page.locator('.radar-brief .brief-body').evaluate("""root => [...root.children].map(e =>
      e.classList.contains('report-paragraph') ? 'paragraph' :
      e.classList.contains('report-chart') ? 'figure' :
      e.classList.contains('table-scroll') ? 'table' :
      e.tagName === 'H3' ? 'heading' : '').filter(Boolean)""")
    assert order[:4] == ['heading','paragraph','figure','table']
    page.evaluate('closeContentPanel()')
    page.evaluate("saveHostedJobs(hostedJobKey(),[])")
    page.reload()


def verify_ask_indicator(page, output):
    page.evaluate(FIXTURES)
    page.evaluate("""() => {
      const previous=mobileApi.request;
      Object.defineProperty(mobileApi,'demo',{get:()=>false,configurable:true});
      mobileApi.request=(path,opts)=>{
        if(path==='/ask'||path==='/custom-topics'){
          return new Promise((resolve,reject)=>{
            window.mockReply={resolve,reject,frame:opts.onFrame};
          });
        }
        return previous(path,opts);
      };
      resetChat(); switchTab('ask');
    }""")
    dots = page.locator('#chatFeed .thinking-dots')
    page.locator('#aiInput').fill('江苏省 ADC 药物有哪些进展？')
    page.locator('#aiInput').press('Enter')
    dots.wait_for()
    assert dots.locator('i').count() == 3
    assert dots.evaluate("el => getComputedStyle(el.firstChild).animationName === 'none'")
    page.emulate_media(reduced_motion='no-preference')
    assert dots.evaluate("""el => {
      const styles=Array.from(el.children, dot=>getComputedStyle(dot));
      return styles.every(s=>s.animationName==='ask-pulse') &&
        new Set(styles.map(s=>s.animationDelay)).size===3;
    }""")
    page.screenshot(path=str(output / 'ask-thinking.png'))
    page.evaluate("mockReply.frame({kind:'progress',text:'正在查询证据'})")
    page.evaluate("mockReply.frame({kind:'delta',text:'正在输出的正文'})")
    page.get_by_text('正在输出的正文',exact=True).wait_for()
    assert dots.is_visible()
    page.evaluate("mockReply.resolve({data:{answer_blocks:[{type:'paragraph',text:'完整回答'}]}})")
    page.get_by_text('完整回答',exact=True).wait_for()
    assert not dots.count()
    page.emulate_media(reduced_motion='reduce')
    page.locator('#aiInput').fill('失败测试')
    page.locator('#aiInput').press('Enter')
    dots.wait_for()
    page.evaluate("mockReply.reject(new Error('模拟问答失败'))")
    page.get_by_text('模拟问答失败').wait_for()
    assert not dots.count()
    page.evaluate("openHostedTopicComposer('江苏省 ADC 药物',true)")
    page.get_by_role('button', name='生成专报').click()
    page.locator('#contentBody .thinking-dots').wait_for()
    page.evaluate("mockReply.reject(new Error('模拟调研失败'))")
    page.get_by_text('模拟调研失败').wait_for()
    assert not page.locator('#contentBody .thinking-dots').count()
    page.reload()


def verify_hosted_ask(page):
    page.evaluate(FIXTURES)
    page.evaluate("""() => {
      const request = mobileApi.request;
      Object.defineProperty(mobileApi,'demo',{get:()=>false,configurable:true});
      mobileApi.request = async (path, options={}) => {
        if(path==='/ask/history') return {data:{items:[{conversation_id:'chat-one',question:'历史提问',can_follow:true}]}};
        if(path==='/ask/history/chat-one') return {data:{can_follow:true, turns:[{question:'历史提问',answer:{answer_blocks:[{type:'paragraph',text:'历史回答'}]}}]}};
        if(path!=='/ask') return request(path,options);
        window.askBody = options.body;
        if(options.body.query==='停止测试') return new Promise((resolve,reject) =>
          options.signal.addEventListener('abort',()=>reject(new DOMException('aborted','AbortError'))));
        return {status:'normal',data:{conversation_id:'chat-one',can_follow:true,coverage_statement:'仅覆盖已公开公告',
          answer_blocks:[{type:'paragraph',text:'公告摘要 **4 家** [1]\\n\\n- 第一项\\n- 第二项\\n\\n|名称|数量|\\n|---|---|\\n|样本|4|',citation_ids:['c1']}],
          citations:[{id:'c1',label:'测试出处',version_id:'v1',provenance_proof:'proof'}]}};
      };
      mobileApi.writeLocal(profileKey('affiliations'), ['中国药科大学','XX医药有限公司']);
      resetChat();switchTab('ask');
    }""")
    page.locator('#aiInput').fill('百利天恒公告')
    page.locator('#aiInput').press('Enter')
    page.get_by_text('仅覆盖已公开公告',exact=True).wait_for()
    assert page.evaluate('window.askBody') == {'query':'百利天恒公告',
      'user_affiliations':['中国药科大学','XX医药有限公司']}
    assert '公告摘要' in page.locator('#chatFeed').inner_text()
    page.locator('#chatFeed .cite-btn').first.wait_for()
    assert page.locator('#chatFeed .ask-md strong').inner_text() == '4 家'
    assert page.locator('#chatFeed .ask-md li').count() == 2
    assert page.locator('#chatFeed .ask-table td').count() == 2
    page.locator('#chatFeed .ask-sources summary').click()
    assert '测试出处' in page.locator('#chatFeed .ask-source').inner_text()
    assert page.locator('#chatFeed .ask-answer').evaluate('el => el.scrollWidth <= el.clientWidth')
    page.locator('#aiInput').fill('停止测试')
    page.locator('#aiInput').press('Enter')
    page.get_by_role('button',name='停止问答').click()
    page.get_by_text('问答已停止。',exact=True).wait_for()
    assert not page.locator('#chatFeed .thinking-dots').count()
    assert '公告摘要' in page.locator('#chatFeed').inner_text()
    page.evaluate("openAskHistory()")
    page.get_by_role('button', name='历史提问').click()
    page.get_by_text('历史回答',exact=True).wait_for()
    page.locator('#aiInput').fill('继续追问')
    page.locator('#aiInput').press('Enter')
    page.get_by_text('仅覆盖已公开公告',exact=True).wait_for()
    assert page.evaluate('window.askBody') == {'query':'继续追问','conversation_id':'chat-one',
      'user_affiliations':['中国药科大学','XX医药有限公司']}
    page.evaluate('''() => {
      Object.defineProperty(mobileApi,'hostedTopics',{get:()=>true,configurable:true});
      setAiMode('deep');
      askRadar('比较省内临床试验');
    }''')
    assert page.locator('#hostedPeriod').inner_text() == '仅生成一次专报'
    assert page.locator('#hostedTopicQuery').input_value() == '比较省内临床试验'
    page.evaluate('''() => {
      const report=renderRadarBrief({blocks:[
        {text:'【核心提要】核查[R3]（据媒体）'},
        {type:'table',headers:['机构','数量'],rows:[['甲',2]]},
        {type:'chart-json',data:{chart_type:'bar',labels:['甲'],series:[2]}},
        {text:'P0 核查原件'}],citations:[{id:'R3',label:'原件'}]},'专报',()=>{});
      document.getElementById('contentBody').replaceChildren(report);
    }''')
    assert page.locator('.radar-brief table td').count()==2
    assert page.locator('.radar-brief figure i').count()==1
    page.locator('.radar-brief button').first.click()
    assert page.locator('.radar-brief details').evaluate('n=>n.open')
    page.evaluate('''() => {
      const key=hostedJobKey();
      mobileApi.writeLocal(key,[]);
      const original=mobileApi.request;
      mobileApi.request=async (path,opts)=>{
        if(path==='/custom-topics')return {data:{items:[],job_ids:['31']}};
        if(path==='/custom-topics/job-previews')
          return {data:{items:[{job_id:'31',status:'succeeded',result:{title:'调研样稿',summary:'列表预览'}}]}};
        if(path==='/custom-topics/jobs/31')return {data:{job_id:'31',status:'succeeded',
          result:{title:'调研样稿',as_of:'2026-12-15',answer_blocks:[
            {heading:'核心提要',text:'要点',cites:['F22.1','F22.1']},
            {heading:'成因与反证',text:'证据[W1]',cites:['W1']},
            {heading:'成因与反证',text:'P0 跟踪原件'}],
            citations:[{id:'F22.1',label:'记录'},{id:'W1',label:'联网'}],
            internet_context:[{id:'W1',title:'联网原文',url:'https://example.org/r',quote:'原文摘录'}]}}};
        return original(path,opts);
      };
      const target=document.getElementById('contentBody');
      mountHostedTopics(target,nextSerial('topics'));
    }''')
    page.get_by_role('button',name='调研样稿').wait_for()
    assert page.locator('#contentBody .content-preview').inner_text() == '列表预览'
    assert not page.locator('#contentBody .research-wait').count()
    page.get_by_role('button',name='调研样稿').click()
    page.locator('.radar-brief .brief-label').wait_for()
    assert page.locator('.radar-brief h3').all_text_contents()==['成因与反证']
    assert page.locator('.radar-brief .cite-source').count()==1
    page.locator('.radar-brief .cite-web').click()
    assert page.locator('.radar-brief details').evaluate('n=>n.open')
    assert page.locator('.radar-brief details a').get_attribute('href')=='https://example.org/r'
    assert page.locator('.radar-brief').evaluate('n=>n.scrollWidth<=n.clientWidth')
    page.evaluate("""() => {
      window.pdfCapture = null;
      window.AndroidMobile = {
        beginPdfDocument(id, title) { window.pdfCapture = {id, title, chunks: []}; },
        appendPdfDocument(id, chunk) {
          if (window.pdfCapture?.id === id) window.pdfCapture.chunks.push(chunk);
        },
        finishPdfDocument(id) {
          const capture = window.pdfCapture;
          if (capture?.id !== id) return;
          capture.html = capture.chunks.join('');
          delete capture.chunks;
          setTimeout(() => window.bioPdfEvent(id, {status: 'ready'}), 0);
        },
        cancelPdfDocument() {}
      };
    }""")
    page.get_by_role('button', name='生成并预览 PDF', exact=True).click()
    page.wait_for_function('Boolean(window.pdfCapture?.html)')
    capture = page.evaluate('window.pdfCapture')
    assert capture['title'] == '调研样稿'
    assert '成因与反证' in capture['html'] and '联网原文' in capture['html']
    assert 'https://example.org/r' in capture['html']
    assert 'pdf-expanded' in capture['html']
    assert '<details' not in capture['html'] and '<button' not in capture['html']
    page.wait_for_function("() => { const b=document.querySelector('#contentHeaderActions .pdf-header-action'); return b && !b.disabled && b.textContent === 'PDF'; }")
    assert page.locator('#contentHeaderActions .pdf-header-action').inner_text() == 'PDF'
    page.evaluate('delete window.AndroidMobile')
    page.evaluate('mobileApi.writeLocal(hostedJobKey(),[])')
    page.reload()


def verify_citation_folding(page):
    result = page.evaluate("""async () => {
      const host = document.createElement('div');
      host.id = 'citation-audit-host';
      host.style.cssText = 'position:absolute;left:-9999px;top:0;width:360px';
      document.body.append(host);
      const ids = ['F1','F2','F3','W1'];
      const paragraphs = [
        {type:'paragraph',heading:'核心判断',text:'第一段结论。',cites:ids},
        {type:'paragraph',heading:'核心判断',text:'第二段补充。',cites:ids},
        {type:'paragraph',heading:'下一节',text:'另一段结论。',cites:ids},
        {type:'paragraph',heading:'少量依据',text:'只有两个依据。',cites:['F1','F2']},
        {type:'paragraph',heading:'少量依据',text:'重复的两个依据。',cites:['F1','F2']}
      ];
      const report = renderRadarBrief({
        title:'引用折叠测试', answer_blocks:paragraphs,
        citations:[{id:'F1',label:'登记资料一'},{id:'F2',label:'登记资料二'},
          {id:'F3',label:'登记资料三'},{id:'W1',label:'网络资料'}],
        internet_context:[{id:'W1',title:'网络原文',url:'https://example.org/cite',quote:'摘录'}]
      }, '专题', ()=>{});
      host.append(report);
      const hostedFolds = [...report.querySelectorAll('.brief-cites-fold')];
      const firstFold = hostedFolds[0]?.querySelector('details');
      const firstList = hostedFolds[0]?.querySelector('.brief-cite-list');
      const before = {open:Boolean(firstFold?.open), listBoxes:firstList?.getClientRects().length || 0};
      firstFold?.querySelector('summary')?.click();
      const after = {open:Boolean(firstFold?.open), listBoxes:firstList?.getClientRects().length || 0};
      firstList?.querySelector('button')?.click();
      const appendixOpen = Boolean(report.querySelector('.brief-appendix')?.open);
      const hostedHtml = await ReportPdf.buildDocument('引用折叠测试', report);
      const parsedHosted = new DOMParser().parseFromString(hostedHtml, 'text/html');

      const legacy = document.createElement('div');
      legacy.className = 'reader-report';
      legacy.append(...renderDocumentBlocks({
        blocks:[
          {type:'heading',block_id:'h1',level:1,text:'第一节'},
          {type:'paragraph',block_id:'p1',text:'第一段。',citation_ids:['c1']},
          {type:'paragraph',block_id:'p2',text:'第二段。',citation_ids:['c1']},
          {type:'heading',block_id:'h2',level:1,text:'第二节'},
          {type:'paragraph',block_id:'p3',text:'第三段。',citation_ids:['c1']}
        ], citations:[{id:'c1'}]
      }, new Map([['c1',[1,2,3,4]]]), new Map()));
      document.body.append(legacy);
      const legacyFolds = [...legacy.querySelectorAll('.article-cite-fold')];
      const legacyList = legacyFolds[0]?.querySelector('.article-cite-list');
      const legacyBefore = {hidden:Boolean(legacyList?.hidden), boxes:legacyList?.getClientRects().length || 0};
      legacyFolds[0]?.querySelector('.article-cite-toggle')?.click();
      const legacyAfter = {hidden:Boolean(legacyList?.hidden), boxes:legacyList?.getClientRects().length || 0};
      const legacyHtml = await ReportPdf.buildDocument('旧专题引用测试', legacy);
      const parsedLegacy = new DOMParser().parseFromString(legacyHtml, 'text/html');
      const output = {
        hostedFolds:hostedFolds.length,
        hostedSmall:report.querySelectorAll('.brief-cites:not(.brief-cites-fold)').length,
        hostedButtons:report.querySelectorAll('.brief-cite-list button').length,
        hostedSummary:hostedFolds[0]?.querySelector('summary')?.textContent,
        before, after, appendixOpen,
        hostedPdfFolds:parsedHosted.querySelectorAll('.brief-cites-fold').length,
        hostedPdfRefs:parsedHosted.body.textContent.includes('登记资料一'),
        legacyFolds:legacyFolds.length,
        legacyButtons:legacy.querySelectorAll('.article-cite-list button').length,
        legacyBefore, legacyAfter,
        legacyPdfFolds:parsedLegacy.querySelectorAll('.article-cite-fold').length
      };
      host.remove(); legacy.remove();
      return output;
    }""")
    assert result['hostedFolds'] == 2, result
    assert result['hostedSmall'] == 1 and result['hostedButtons'] == 8, result
    assert result['hostedSummary'] == '依据 4 条', result
    assert result['before']['open'] is False, result
    assert result['after']['open'] is True and result['after']['listBoxes'] > 0, result
    assert result['appendixOpen'] is True, result
    assert result['hostedPdfFolds'] == 0 and result['hostedPdfRefs'] is True, result
    assert result['legacyFolds'] == 2 and result['legacyButtons'] == 8, result
    assert result['legacyBefore'] == {'hidden':True,'boxes':0}, result
    assert result['legacyAfter']['hidden'] is False and result['legacyAfter']['boxes'] > 0, result
    assert result['legacyPdfFolds'] == 0, result


def verify_request_reuse(page):
    page.reload()
    page.evaluate(FIXTURES)
    page.evaluate("""async () => {
      const wait=ms=>new Promise(resolve=>setTimeout(resolve,ms));
      await wait(10);
      Object.defineProperties(mobileApi,{
        demo:{get:()=>false},resumableAsk:{get:()=>true},facultyAccess:{get:()=>true},readerActions:{get:()=>true}
      });
      const calls=[], signals=[];
      mobileApi.request=async(path,opts={})=>{
        calls.push(path);
        if(path==='/faculty/overview') {
          signals.push(opts.signal);
          await new Promise(resolve=>opts.signal.addEventListener('abort',resolve,{once:true}));
          throw Error('cancelled');
        }
        if(path==='/ask/history/history-test') return {data:opts.params.before
          ? {turns:[{question:'早期问题',answer:{answer_blocks:[]}}]} : {before:1,turns:[]}};
        return {status:'normal',data:{items:[],live_topics:[],milestones:[],searches:[]}};
      };
      restoreLatestAsk=true;
      resumeAsk(); $('nav-ask').click(); window.dispatchEvent(new Event('online'));
      await wait(5);
      await restoreAsk('history-test',null,true);
      const more=$('chatFeed').querySelector('.earlier-turns');
      more.click(); more.click(); more.click();
      await wait(5);
      if($('chatFeed').querySelectorAll('.bubble-user').length!==1) throw Error('重复插入历史');
      for(const tab of ['calendar','topics','pulse']){
        for(let i=0;i<10;i++) $('nav-'+tab).click();
        await wait(5);
      }
      openSearch(); $('searchInput').value='ADC';
      for(const scope of ['cards','archive','cards']) await submitSearch(null,scope);
      closeSearch();
      await openNotifications(); closeContentPanel();
      mobileApi.writeLocal(profileKey('name'),null);
      openFaculty();
      const input=document.querySelector('.faculty-dashboard input');
      input.value='abc';input.dispatchEvent(new Event('input'));
      await wait(330);
      closeContentPanel();
      if(signals.length!==2 || !signals.every(s=>s.aborted)) throw Error('教师页遗留请求');
      for(const path of ['/ask/runs/latest','/calendar','/topics','/feed','/me/profile']){
        if(calls.filter(c=>c===path).length!==1) throw Error(path+': '+calls.join());
      }
    }""")
    page.reload()


def verify_ask_reconnect(page):
    page.evaluate(FIXTURES)
    page.evaluate('''() => {
      const previous = mobileApi.request;
      Object.defineProperty(mobileApi,'demo',{get:()=>false,configurable:true});
      Object.defineProperty(mobileApi,'resumableAsk',{get:()=>true,configurable:true});
      window.submitted = 0;
      window.stopped = 0;
      window.runReads = 0;
      window.mockRun = null;
      mobileApi.request = async (path,options={})=>{
        if(path==='/ask'){
          window.submitted++;
          window.mockRun={request_id:options.body.request_id,status:'running',
            question:options.body.query,preview:'后台查询中'};
          if (submitted===1) await new Promise(resolve=>{window.dropStream=resolve;});
          throw new Error('simulated disconnect');
        }
        if(path==='/ask/runs/latest')return {data:{run:window.mockRun}};
        if(path==='/ask/history/answer-id')return {data:{can_follow:true,turns:[
          {question:'查询进展',answer:{answer_blocks:[{text:'重启后恢复的回答',type:'paragraph'}]}}]}};
        if(path==='/ask/runs/'+window.mockRun?.request_id+'/stop'){
          window.stopped++;
          return {data:{status:'cancelled'}};
        }
        if(path==='/ask/runs/'+window.mockRun?.request_id){
          runReads++;
          return {data:window.mockRun};
        }
        return previous(path,options);
      };
      resetChat();switchTab('ask');
    }''')
    page.locator('#aiInput').fill('查询进展')
    page.locator('#aiInput').press('Enter')
    page.wait_for_function('!!window.dropStream')
    page.evaluate("""()=>{
      switchTab('pulse');switchTab('ask');
      document.dispatchEvent(new Event('visibilitychange'));
      window.dispatchEvent(new Event('online'));
    }""")
    assert page.evaluate("runReads===0 && submitted===1")
    page.evaluate("dropStream()")
    page.get_by_text('后台查询中',exact=True).wait_for()
    assert page.evaluate("runReads===1")
    assert page.evaluate("Boolean(window.mockRun.request_id)")
    page.evaluate('''() => {
      window.dispatchEvent(new Event('pagehide'));
      resetChat();
      restoreLatestAsk=true;
      switchTab('ask');
    }''')
    page.get_by_text('后台查询中',exact=True).wait_for()
    assert page.locator('#chatFeed .thinking-dots').is_visible()
    page.evaluate('''() => {
      window.mockRun.status='succeeded';
      window.mockRun.answer={conversation_id:'answer-id',can_follow:true,
        answer_blocks:[{text:'断线后完成的回答',type:'paragraph'}]};
      window.dispatchEvent(new Event('online'));
    }''')
    page.get_by_text('断线后完成的回答',exact=True).wait_for()
    assert not page.locator('#chatFeed .thinking-dots').count()
    assert page.evaluate("submitted===1 && stopped===0 && state.conversation==='answer-id'")
    page.evaluate('''() => {
      window.mockRun.conversation_id='answer-id';
      resetChat();
      restoreLatestAsk=true;
      switchTab('pulse');
      return resumeAsk();
    }''')
    assert page.evaluate("state.tab==='pulse' && state.conversation==='answer-id'")
    page.evaluate("switchTab('ask')")
    page.get_by_text('重启后恢复的回答',exact=True).wait_for()
    page.locator('#aiInput').fill('追问')
    page.locator('#aiInput').press('Enter')
    page.get_by_text('后台查询中',exact=True).wait_for()
    page.get_by_role('button',name='停止问答').click()
    page.get_by_text('问答已停止。',exact=True).wait_for()
    assert page.evaluate("submitted===2 && stopped===1")
    page.reload()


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
    }""")
    assert not page.locator('#contentOverlay').is_visible()
    page.evaluate("""async () => {
      noticeFixture={total:1,items:[{notice_id:'notice-one',title:'关注的主题有新快讯',
        summary:'平台已发布新快讯，点击查看内容。',doc_id:'layout-test',doc_type:'article',read:false}]};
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
    page.evaluate("""() => {
      const original = mobileApi.request;
      mobileApi.request = (path, options) => {
        if (path==='/notifications' && options.params.unread_only) {
          mobileApi.request = original;
          window.oldBadgeSignal = options.signal;
          return new Promise(resolve => {window.oldBadge=()=>resolve({total:1,data:{items:noticeFixtureBefore}})});
        }
        return original(path, options);
      };
      const noticeFixtureBefore = noticeFixture.items;
      void refreshInAppNotifications();
    }""")
    page.get_by_role('button', name='查看内容', exact=True).click()
    page.locator('.reader-article').wait_for()
    page.evaluate('oldBadge()')
    assert page.evaluate('oldBadgeSignal.aborted')
    assert not page.locator('#inAppNotice').is_visible()
    assert not page.locator('#notificationDot').is_visible()
    assert page.locator('#contentHeaderActions').get_by_role('button', name='全部标为已读').count() == 0
    assert page.locator('#contentHeaderActions').get_by_role('button', name='分享', exact=True).is_visible()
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


def verify_notification_paging(page):
    page.evaluate("""async () => {
      const original = mobileApi.request;
      try {
        for (const modern of [true, false]) {
          const messages = Array.from({length:22}, (_,i) => ({
            notice_id:'row-'+i, title:'通知'+i, summary:'测试内容'
          }));
          mobileApi.request = async (path, options) => {
            if (path !== '/notifications' || options.params.unread_only) return original(path, options);
            const {page, after_id} = options.params;
            if (page === 1) {
              return {data:{items:messages.slice(0,20), next_page:2, next_after_id:modern ? 'row-19' : null}};
            }
            if (modern ? after_id !== 'row-19' : page !== 2) throw Error('通知分页参数不正确');
            return {data:{items:messages.slice(20)}};
          };
          await openNotifications();
          await document.querySelector('#contentBody list-tail').load();
          const rows = document.querySelectorAll('#contentBody .document-notification');
          if (rows.length !== 22 || !rows[20].textContent.includes('通知20')) throw Error('翻页丢失通知');
          closeContentPanel();
        }
      } finally { mobileApi.request = original; }
    }""")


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
    choose(page, page.get_by_label('执行频率'), 'daily')
    assert not page.locator('#scheduleWeekday').is_visible()
    choose(page, page.get_by_label('执行频率'), 'weekly')
    assert page.locator('#scheduleWeekday').is_visible()
    choose(page, page.get_by_label('星期', exact=True), '0')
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
    assert page.locator('.bottom-nav .nav-item').all_text_contents() == ['快讯', '专题', '问雷达', '日历', '我的']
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
        for identity in ('headerNotifications', 'headerTasks') if tab in ('topics', 'ask') else ('headerNotifications',):
            box = page.locator('#' + identity).bounding_box()
            assert box['width'] >= 44 and box['x'] + box['width'] <= width + 1, box
    page.locator('#nav-profile').click()
    page.screenshot(path=str(output / f'profile-{width}.png'))
    page.locator('#tab-profile').get_by_role('button', name='配置', exact=True).last.click()
    assert page.locator('#settingsOverlay').is_visible()
    assert page.locator('#environmentBadge').is_visible()
    page.locator('#password').fill('temporary-test-value')
    page.locator('#revealPassword').click()
    assert page.locator('#password').get_attribute('type') == 'text'
    page.screenshot(path=str(output / f'configuration-{width}.png'))
    assert page.evaluate('bioBack()')
    assert page.locator('#tab-profile').is_visible()
    assert page.locator('#password').input_value() == ''
    assert not page.locator('#environmentBadge').is_visible()
    page.locator('#tab-profile').get_by_role('button', name='编辑资料', exact=True).click()
    page.locator('#profileDisplayName').fill('测试用户')
    page.locator('#profileAffiliations').fill('中国药科大学\nXX医药有限公司\n中国药科大学')
    page.get_by_role('button', name='保存', exact=True).click()
    page.locator('#contentOverlay').wait_for(state='hidden')
    assert page.locator('#profileAffiliationsSummary').inner_text() == '中国药科大学 · XX医药有限公司'
    assert page.evaluate('profileAffiliations()') == ['中国药科大学', 'XX医药有限公司']
    page.locator('#tab-profile').get_by_role('button', name='使用说明').click()
    assert page.locator('#contentTitle').inner_text() == '使用说明'
    assert '提交后自动进入“我的专题”' in page.locator('#contentBody').inner_text()
    page.evaluate('bioBack()')
    assert page.locator('#tab-profile').is_visible()
    page.locator('#tab-profile').get_by_role('button', name='数据说明').click()
    page.get_by_text('测试资料来源', exact=True).wait_for()
    page.evaluate('bioBack()')
    page.locator('#headerNotifications').click()
    assert page.locator('#contentTitle').inner_text() == '通知'
    assert page.evaluate('state.pulseCategory') == 'all'
    page.get_by_role('button', name='全部标为已读', exact=True).wait_for()
    page.evaluate('bioBack()')
    page.locator('#nav-pulse').click()
    page.locator('#pulseSignalList .content-title').wait_for()


def verify_legacy_lists(page):
    page.reload()
    assert page.evaluate("""async () => {
      const [feed, topics] = await Promise.all([mobileApi.request('/pulse'), mobileApi.request('/topics')]);
      return mobileApi.demo && feed.data.important_signals.length > 0 && topics.data.live_topics.length > 0;
    }""")
    page.evaluate("""async () => {
      const original = mobileApi.request;
      mobileApi.request = async path => path === '/objects/old'
        ? new Promise(resolve => { window.resolveObject = resolve; })
        : {status:'normal',data:{header:{name_cn:'测试药物',object_id:'fresh'},layer2_pipelines:[{reg_no:'TEST-123'}]}};
      window.oldObject = openObjectPage('old');
      await openObjectPage('fresh');
      mobileApi.request = original;
    }""")
    page.locator('#objPageBody .layer-tab').nth(1).click()
    assert 'TEST-123' in page.locator('#objPageBody').inner_text()
    page.evaluate("""async () => {
      closeObjectPage();
      resolveObject({status:'normal',data:{header:{name_cn:'旧档案',object_id:'old'}}});
      await oldObject;
    }""")
    assert page.locator('#objPageBody').text_content() == ''
    requests = page.evaluate("""async () => {
      const pages = [];
      const topic = {topic_id:'demo', label:'示例专题', source:'platform'};
      mobileApi.request = async (path, {params} = {}) => {
        if (path === '/topics') return {status:'normal', data:{live_topics:[topic], reports:[]}};
        if (path !== '/pulse') throw Error(path);
        pages.push([params.page, params.track, params.category]);
        return {status:'normal', total:21, data:{pinned_topics:[topic],
          important_signals:[{title:'示例快讯'+params.page}]}};
      };
      state.pulseTrack='ADC';
      state.pulseCategory='reg';
      await renderPulse();
      await document.querySelector('#pulseSignalList list-tail').load();
      await renderReports();
      return pages;
    }""")
    assert requests == [[1,'ADC','reg'],[2,'ADC','reg']]
    assert page.locator('#pulseSignalList .signal-row').count() == 2
    assert '示例专题' in page.locator('#reportList').text_content()
    page.locator('#homeQuickTopics .quick-item').last.evaluate('el=>el.click()')
    assert page.locator('#mcpBuilderOverlay.open').count() == 1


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
      window.channelRuns=0;
      const publicTheme={topic_id:'library-test',kind:'brief',source:'platform',status:'active',title:'ADC 监管动态',
        prompt:'持续关注 ADC 监管变化',lookback_days:7,config_revision:1,scope:{},schedule:{},
        available_content_count:1,recommendation_reason:'已有 1 篇内容可直接阅读',reports:{items:[{
          id:'layout-test',kind:'brief',title:'已有的监管快讯',summary:'已经生成的内容',published_at:'2026-12-10'}]}};
      const original=mobileApi.request;
      mobileApi.request=async(path,options={})=>{
        if(path.startsWith('/brief-channels') || path==='/research/start' || path==='/articles/generate')
          throw Error('Unexpected generation request: '+(++channelRuns));
        if(path==='/topic-library/following') return {data:{items:publicTheme.subscribed?[publicTheme]:[]}};
        if(path==='/topics/library-test/subscribe') {publicTheme.subscribed=options.body.push;return {data:{}};}
        if(path==='/jobs/channel-job/status') return {data:{status:'queued'}};
        if(path==='/topic-library') return {data:{items:[publicTheme],next_offset:null}};
        if(path==='/topics/library-test') return {data:publicTheme};
        return original(path,options);
      };
    }""")
    page.get_by_role('button', name='按主题浏览', exact=True).click()
    page.get_by_role('button', name='查看主题与已有内容', exact=True).click()
    page.get_by_role('button', name='已有的监管快讯', exact=True).wait_for()
    page.screenshot(path=str(output / f'topic-library-{width}.png'))
    page.get_by_role('button', name='已有的监管快讯', exact=True).click()
    page.locator('.reader-article').wait_for()
    assert page.evaluate('channelRuns') == 0, 'Reading shared content must not generate again'
    page.evaluate('bioBack()')
    page.get_by_role('button', name='关注', exact=True).click()
    page.get_by_role('button', name='已关注 · 取消', exact=True).wait_for()
    assert page.evaluate('channelRuns') == 0, 'Following must not generate'
    assert not page.get_by_role('button', name='按我的需求生成', exact=True).count()
    page.evaluate('closeContentPanel()')


def verify_reader_tools(page, output):
    page.evaluate(FIXTURES)
    page.evaluate("""() => {
      const old = mobileApi.request;
      Object.defineProperties(mobileApi, {
        readerTools:{get:()=>true, configurable:true}, readerActions:{get:()=>true, configurable:true},
        campusActive:{get:()=>true, configurable:true}
      });
      window.deviceActive = true;
      window.avatarBytes = '';
      mobileApi.request = async (path, options={}) => {
        if (path==='/me/profile') return {data:{nickname:'测试账号',searches:[],avatar:avatarBytes}};
        if (path==='/me/avatar') {avatarBytes=options.body.pixels;return {data:{updated:true}};}
        if (path==='/me/feedback') {window.sentMessage=options.body.message;return {data:{id:'ok'}};}
        if (path==='/me/devices') return {data:{items:deviceActive?[{id:'test',created_at:'2026-12-11'}]:[]}};
        if (path==='/me/devices/test/revoke') {deviceActive=false;return {data:{revoked:true}};}
        if (path==='/discovery') return {data:{items:[],terms:[]}};
        return old(path,options);
      };
      refreshConnection('profile');
    }""")
    page.get_by_role('button',name='编辑资料').click()
    page.locator('.avatar-controls input').set_input_files(str(ROOT/'app/src/main/assets/profile-lake.png'))
    page.locator('.avatar-controls canvas').wait_for()
    assert page.evaluate('atob(avatarBytes).length') == 65536
    page.screenshot(path=str(output/'avatar-tools.png'))
    page.get_by_role('button',name='恢复默认',exact=True).click()
    page.locator('.avatar-controls canvas').wait_for(state='detached')
    page.evaluate('bioBack()')
    page.locator('#feedbackEntry').click()
    page.get_by_label('意见或建议').fill('测试消息')
    page.get_by_role('button',name='提交反馈').click()
    assert page.evaluate('sentMessage') == '测试消息'
    page.get_by_role('button',name='账号与安全').click()
    page.get_by_role('button',name='下线',exact=True).click()
    page.get_by_role('button',name='确认下线',exact=True).click()
    assert not page.evaluate('deviceActive')


def verify_brief_withdrawal(page):
    page.evaluate(FIXTURES)
    page.evaluate("""() => {
      const old = mobileApi.request;
      const publication = {id:'public-copy', revision:3, status:'published'};
      window.withdrawals = [];
      mobileApi.request = async (path, opts={}) => {
        if(path==='/articles/original') return {data:{id:'original', title:'私人原稿',
          source:'user', sections:[], own_publication:{...publication}}};
        if(path==='/articles/public-copy/withdraw') {
          withdrawals.push(opts.body);
          publication.status='withdrawn';
          return {data:{status:'withdrawn'}};
        }
        return old(path,opts);
      };
    }""")
    page.evaluate("openGeneratedArticle('layout-test')")
    control = page.get_by_role('button', name='撤回公开快讯', exact=True)
    assert control.count() == 0
    page.evaluate("openGeneratedArticle('original')")
    page.once("dialog", lambda dialog: dialog.dismiss())
    control.click()
    assert page.evaluate("withdrawals") == []
    page.once("dialog", lambda dialog: dialog.accept())
    control.click()
    page.locator('#contentBody').get_by_text('已撤回公开快讯，私人原稿已保留。', exact=True).wait_for()
    assert control.count() == 0
    assert page.evaluate("withdrawals") == [{"expected_revision": 3}]
    page.evaluate('bioBack()')


def verify_account_reading(page, output):
    page.evaluate(FIXTURES)
    page.evaluate("""() => {
      Object.defineProperty(mobileApi,'readerActions',{get:()=>true,configurable:true});
      Object.defineProperty(mobileApi,'calendarFollows',{get:()=>true,configurable:true});
      let followed = false;
      const old = mobileApi.request;
      const article = {id:'sync-test',title:'同步测试',favorited:false,liked:false,sections:[]};
      mobileApi.request = async (path, opts={}) => {
        if(path==='/articles/sync-test') return {data:{...article}};
        if(path==='/me/profile') return {data:{nickname:'同步昵称',searches:[]}};
        if(path==='/discovery') return {data:{items:[],terms:[]}};
        if(path==='/docs/sync-test/likes/state') return {data:{enabled:article.liked=opts.body.enabled}};
        if(path==='/docs/sync-test/favorites/state') return {data:{enabled:article.favorited=opts.body.enabled}};
        if(path==='/me/reading/favorites') return {data:{items:article.favorited?[article]:[]}};
        if(path==='/me/reading/likes') return {data:{items:article.liked?[article]:[]}};
        if(path==='/calendar/follow') return {data:{is_reminded:followed=opts.body.enabled}};
        if(path==='/calendar') return {status:'normal',data:{milestones:[{title:'测试节点',is_reminded:followed,milestone_id:'sync',date_precision:'exact',date:opts.params.month+'-16'}]}};
        return old(path,opts);
      };
      refreshConnection('profile');
    }""")
    page.locator('#profileName').get_by_text('同步昵称').wait_for()
    page.evaluate("openGeneratedArticle('sync-test')")
    bar = page.locator('#articleActionBar')
    for label in ('点赞','收藏'):
        bar.get_by_role('button', name=label, exact=True).click()
    page.evaluate('bioBack()')
    page.locator('#myLikes').click()
    page.locator('#contentBody .feed-article-button').click()
    assert bar.locator('[aria-pressed=true]').count() == 2
    bar.get_by_role('button', name='点赞').click()
    page.evaluate('bioBack()')
    page.get_by_text('还没有点赞的资讯。').wait_for()
    page.evaluate('bioBack()')
    page.locator('#nav-calendar').click()
    calendar = page.locator('#calendarFilter')
    calendar.click()
    page.screenshot(path=str(output / 'calendar-choices.png'))
    page.get_by_role('button', name='取消', exact=True).click()
    assert calendar.inner_text() == '本月全部'
    calendar.click()
    page.mouse.click(8, 8)
    assert not page.locator('.choice-sheet[open]').count()
    calendar.click()
    assert page.evaluate('bioBack()') and calendar.inner_text() == '本月全部'
    choose(page, page.locator('#calendarFilter'), 'trial')
    page.locator('.day-cell[aria-label$="有事件"]').click()
    assert 28 <= page.locator('.day-cell').count() <= 31
    assert page.locator('.day-dot.has').count() == 1
    page.get_by_role('button', name='关注此节点', exact=True).click()
    page.evaluate('loadCalendar()')
    page.locator('#calList .remind-btn.on').wait_for()
    page.screenshot(path=str(output / 'calendar-sync.png'))
    page.locator('.cal-title').click()
    page.get_by_text('日历事件', exact=True).wait_for()
    assert page.evaluate("document.fonts.size === 0 && getComputedStyle(document.body).fontFamily.includes('system-ui')")


def verify_calendar_originals(page, output):
    page.reload()
    page.evaluate(FIXTURES)
    page.evaluate(r"""() => {
      window.inspections = [];
      window.followChanges = [];
      Object.defineProperty(mobileApi, 'calendarFollows', {get:()=>true, configurable:true});
      const old = mobileApi.request;
      mobileApi.request = async (path, opts={}) => {
        if(path==='/calendar/follow'){
          followChanges.push([opts.body.milestone_id,opts.body.enabled]);
          return {data:{is_reminded:opts.body.enabled}};
        }
        if (path==='/calendar') return {status:'normal',data:{milestones:
          Array.from({length:40}, (_,i)=>({date:opts.params.month+'-12',date_precision:'exact',
            milestone_id:'id'+i,title:'日历测试 '+i,version_id:i===2 ? null : 'v'+i}))}};
        if (path==='/calendar/originals') {
          const ids=opts.body.version_ids;
          inspections.push(ids);
          if (ids.includes('v3') && inspections.filter(batch=>batch.includes('v3')).length>1) {
            return {data:{items:[{version_id:'v3',quoted_excerpt:'再次查询成功'}]}};
          }
          return {data:{
            missing:ids.filter(id=>id==='v1'),
            items:ids.filter(id=>id!=='v1'&&id!=='v3').map(version_id=>({
              version_id, source_name:'测试资料',quoted_excerpt:'**登记摘录** '+version_id,
              original_url:'https://example.org/source'
            }))
          }};
        }
        return old(path,opts);
      };
      switchTab('calendar');
    }""")
    rows = page.locator('#calList .cal-card')
    rows.first.get_by_text('原件 ›').click()
    sheet = page.locator('#provBackdrop.open')
    sheet.locator('.ask-md strong').wait_for()
    assert 'v0' in sheet.inner_text()
    assert sheet.locator('a').get_attribute('href') == 'https://example.org/source'
    page.screenshot(path=str(output / 'calendar-original.png'))
    assert page.evaluate('bioBack()')
    assert not rows.nth(1).locator('calendar-original button').count()
    assert not rows.nth(2).locator('calendar-original').count()
    rows.nth(1).locator('.cal-title').click()
    assert not page.locator('.event-detail calendar-original button').count()
    assert page.evaluate('bioBack()')
    rows.first.locator('.cal-title').click()
    page.locator('.event-detail').get_by_text('查看原件').click()
    assert 'v0' in sheet.inner_text()
    assert page.evaluate('bioBack()') and page.evaluate('bioBack()')
    assert page.evaluate('inspections.flat().filter(id=>id==="v0").length') == 1
    assert page.evaluate('inspections.flat().length') < 30
    rows.nth(3).scroll_into_view_if_needed()
    rows.nth(3).get_by_text('重试原件').click()
    rows.nth(3).get_by_text('原件 ›').click()
    assert '再次查询成功' in sheet.inner_text()
    assert page.evaluate('bioBack()')
    rows.nth(25).scroll_into_view_if_needed()
    rows.nth(25).get_by_text('原件 ›').click()
    assert 'v25' in sheet.inner_text()
    assert page.evaluate('bioBack()')
    assert page.evaluate('inspections.every(batch=>batch.length<=5)')
    page.locator('#calList list-tail').scroll_into_view_if_needed()
    last_watch = rows.nth(35).locator('.remind-btn')
    last_watch.scroll_into_view_if_needed()
    before = page.evaluate('appBody.scrollTop')
    last_watch.click()
    assert last_watch.get_attribute('aria-pressed') == 'true'
    last_watch.click()
    assert last_watch.get_attribute('aria-pressed') == 'false'
    assert page.evaluate('followChanges') == [['id35', True], ['id35', False]]
    assert rows.count() == 40 and page.evaluate('appBody.scrollTop') == before
    page.evaluate("appBody.scrollTop=0")
    page.evaluate("""() => {
      const old=mobileApi.request;
      let count=0;
      mobileApi.request=async(path,opts)=>{
        if(path!=='/calendar/originals') return old(path,opts);
        count++;
        if(count===1) return new Promise(resolve=>{window.oldMonthSignal=opts.signal; window.finishOldMonth=()=>resolve({
          data:{items:[{version_id:'v0',quoted_excerpt:'旧月摘录'}]}
        })});
        if(count===2) throw Error('timeout');
        return {data:{items:[{version_id:'v0',quoted_excerpt:'新月摘录'}]}};
      };
      switchTab('calendar');
    }""")
    page.wait_for_function("() => typeof finishOldMonth==='function'")
    page.evaluate("moveMonth(-1)")
    assert page.evaluate("oldMonthSignal.aborted")
    rows.first.get_by_text('重试原件').wait_for()
    page.evaluate("finishOldMonth()")
    rows.first.get_by_text('重试原件').click()
    rows.first.get_by_text('原件 ›').click()
    assert '新月摘录' in sheet.inner_text() and '旧月摘录' not in sheet.inner_text()
    assert page.evaluate('bioBack()')
    page.evaluate("""() => {
      const original=mobileApi.request;
      mobileApi.request=async(path,opts)=>{
        if(path!=='/calendar')return original(path,opts);
        window.calendarSignal=opts.signal;
        return new Promise(resolve=>{window.finishCalendar=()=>resolve({status:'normal',data:{milestones:[]}});});
      };
      window.lateCalendar=loadCalendar();
      switchTab('profile');
      mobileApi.request=original;
    }""")
    assert page.evaluate("calendarSignal.aborted")
    page.evaluate("async () => {finishCalendar(); await lateCalendar;}")
    assert page.locator('#calList').inner_text() == ''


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
        if(path==='/topics') return {data:{official_topics:[{topic_id:'new_watch',label:'测试专题',description:'专题简介',cover:3}],live_topics: options.params?.view==='mine' ?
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
    assert "topic-3.webp" in page.locator('.official-art').evaluate('e=>getComputedStyle(e).backgroundImage')
    page.locator('.official-art').click()
    page.locator('#contentTitle').get_by_text('测试专题', exact=True).wait_for()
    page.evaluate('closeContentPanel()')
    page.locator('.recommended-copy').click()
    page.locator('.reader-report').wait_for()
    assert '演示数据' in page.locator('#contentBody').inner_text()
    assert page.locator('.article-toc').get_attribute('open') is not None
    assert page.locator('#articleActionBar .document-feedback button').count() == 3
    page.locator('.report-menu summary').click()
    assert page.locator('.report-menu-list button').count() == 2
    page.locator('.report-menu summary').click()
    page.locator('.article-toc button').click()
    page.get_by_role('button', name='查看来源 1', exact=True).first.click()
    assert page.locator('#citation-1').get_attribute('open') is not None
    assert '尚在计划阶段' in page.locator('#contentBody').inner_text()
    page.get_by_role('button', name='导出 DOCX', exact=True).click()
    assert page.evaluate('exportRequested') == 'docx'
    page.evaluate("""() => {
      window.pdfCapture = null;
      window.AndroidMobile = {
        beginPdfDocument(id, title) { window.pdfCapture = {id, title, chunks: []}; },
        appendPdfDocument(id, chunk) {
          if (window.pdfCapture?.id === id) window.pdfCapture.chunks.push(chunk);
        },
        finishPdfDocument(id) {
          const capture = window.pdfCapture;
          if (capture?.id !== id) return;
          capture.html = capture.chunks.join('');
          delete capture.chunks;
          setTimeout(() => window.bioPdfEvent(id, {status: 'ready'}), 0);
        },
        cancelPdfDocument() {}
      };
    }""")
    page.get_by_role('button', name='生成并预览 PDF', exact=True).click()
    page.wait_for_function('Boolean(window.pdfCapture?.html)')
    capture = page.evaluate('window.pdfCapture')
    assert capture['title'] == 'ADC 竞争研究报告'
    assert '<!doctype html>' in capture['html']
    assert '@page { size: A4;' in capture['html']
    assert '核心判断' in capture['html'] and '公开研究资料' in capture['html']
    assert 'pdf-footer' in capture['html'] and '药研雷达 · 专题报告' in capture['html']
    assert '<button' not in capture['html'] and '<script' not in capture['html']
    page.wait_for_function("() => { const b=document.querySelector('#contentHeaderActions .pdf-header-action'); return b && !b.disabled && b.textContent === 'PDF'; }")
    assert page.locator('#contentHeaderActions .pdf-header-action').inner_text() == 'PDF'
    action_bounds = page.locator('#contentHeaderActions > *').evaluate_all(
        "els => els.map(e => { const r = e.getBoundingClientRect(); return [r.left, r.right]; })")
    assert action_bounds and all(left >= 0 and right <= width + 1 for left, right in action_bounds)
    figure_html = page.evaluate("""async () => {
      const holder = document.createElement('div');
      holder.innerHTML = '<article class="radar-brief"><div class="brief-body"><h2>图表专题</h2>' +
        '<figure class="report-chart"><figcaption>数据对比</figcaption><div class="report-chart-slot">' +
        '<button><img alt="图表" src="data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+j4MsAAAAASUVORK5CYII=" onerror="window.pdfUnsafe=1"></button>' +
        '</div></figure><script>window.pdfUnsafe=2</script><button onclick="window.pdfUnsafe=3">危险按钮</button></div></article>';
      return await ReportPdf.buildDocument('图表测试', holder.firstElementChild);
    }""")
    assert 'data:image/png;base64,' in figure_html and '数据对比' in figure_html
    assert '<script' not in figure_html and '<button' not in figure_html
    assert 'onerror' not in figure_html and 'onclick' not in figure_html
    page.evaluate('delete window.AndroidMobile')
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
    page.locator('#contentOverlay').wait_for(state='hidden')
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


def verify_article_images(page, output):
    page.evaluate(FIXTURES)
    page.evaluate("""() => {
      const original=mobileApi.request;
      const chart='/custom-topics/charts/'+'c'.repeat(64)+'.png';
      window.articleImages=[];
      mobileApi.request=async(path,options)=>{
        if(path.startsWith('/media/') || path===chart){
          articleImages.push([path,options?.params?.proof || '']);
          return 'data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+j4MsAAAAASUVORK5CYII=';
        }
        const result=await original(path,options);
        if(path==='/articles/layout-test')Object.assign(result.data,{
          title:'临床试验完成日期调整，后续进度值得关注',
          preprint_notice:'预印本，未经同行评议',
          evidence_sections:[{title:'原始资料',lines:['登记记录']}],
          judgment:{state:'open',claim:'试验登记的预计完成日期延后了一年。',why_flagged:'本次更新涉及主要终点的观察时间。',
            alternatives:['可能是登记信息的例行修订。'],falsifiers:['登记方确认原定时间未变。']},
          blocks:[{type:'judgment_box',block_id:'judgment'},
            {type:'figure',block_id:'figure',media_handle:'m-12',caption:'研究原图',attribution:'原始来源署名'},
            {type:'figure',block_id:'chart',kind:'data_chart',image_url:chart,image_proof:'signed',caption:'各组对比'},
            {type:'figure',kind:'data_chart',image_url:'https://invalid.test',image_proof:'bad',caption:'禁止外链'}]});
        return result;
      };openGeneratedArticle('layout-test');
    }""")
    page.get_by_text('原始来源署名',exact=True).wait_for()
    assert page.locator('#contentBody .article-meta .pill-clue').all_text_contents() == ['预印本']
    assert '未经同行评议' not in page.locator('#contentBody').inner_text()
    assert page.evaluate("""() => {
      const card = generatedArticleCard({title:'样例',preprint_notice:'预印本，未经同行评议',tags:['预印本']});
      return card.querySelector('.content-tags').textContent;
    }""") == '预印本'
    page.locator('.article-figure').last.scroll_into_view_if_needed()
    page.wait_for_function("() => [...document.querySelectorAll('.article-figure img')].filter(e=>e.naturalWidth>0).length===2")
    assert page.evaluate("articleImages") == [['/media/m-12',''], ['/custom-topics/charts/'+'c'*64+'.png','signed']]
    assert page.locator('.document-judgment .pill-judgment').inner_text() == '研判预警'
    assert '例行修订' in page.locator('.document-judgment').inner_text()
    assert '原定时间未变' in page.locator('.document-judgment').inner_text()
    assert page.evaluate("generatedArticleCard({title:'测试',card_kind:'judgment'}).querySelector('.pill-judgment').textContent") == '研判预警'
    assert page.evaluate("generatedArticleCard({title:'测试',card_kind:'lead'}).querySelector('.pill-clue').textContent") == '前沿线索'
    page.locator('.document-judgment').screenshot(path=str(output / 'judgment-v136.png'))
    page.evaluate('closeContentPanel()')


def verify_feed_events(page):
    page.evaluate(FIXTURES)
    page.evaluate("""async () => {
      let pages = 0;
      const tail = listTail(1, async n => {
        pages++;
        return {items:[n],next:n+1};
      }, n => n < 3 ? null : node('div','','next'));
      document.body.prepend(tail);
      try {
        await tail.load();
        await tail.load();
        const more = tail.querySelector('button');
        if (!more || pages !== 2) throw Error('重复页没有暂停自动加载');
        await tail.load();
        if (tail.previousElementSibling?.textContent !== 'next') throw Error('手动加载未恢复');
        tail.previousElementSibling.remove();
      } finally { tail.remove(); }
    }""")
    page.evaluate("""async () => {
      switchTab('pulse');
      await renderGeneratedFeed();
      const original=mobileApi.request;
      try {
        const calls=[];
        mobileApi.request=(path,options)=>new Promise(resolve=>calls.push({path,signal:options.signal,resolve}));
        const pending=Array.from({length:10},()=>renderGeneratedFeed());
        if (calls.length!==1 || calls[0].path!=='/feed') throw Error('重复加载快讯');
        selectFeedColumn('pharmacy');
        pending.push(renderGeneratedFeed());
        if (!calls[0].signal.aborted || calls[1].signal.aborted) throw Error('切换栏目未取消旧请求');
        stopGeneratedFeed();
        if (!calls[1].signal.aborted) throw Error('离开快讯未停止加载');
        selectFeedColumn();
        pending.push(openGeneratedArticle('slow'));
        closeContentPanel();
        if (calls[2].path!=='/articles/slow' || !calls[2].signal.aborted) throw Error('关闭详情未取消读取');
        calls.forEach(call=>call.resolve({status:'normal',data:{items:[]}}));
        await Promise.all(pending);
        stopGeneratedFeed();
        const items=Array.from({length:20},(_,i)=>({id:'feed-'+i,title:'快讯'+i}));
        mobileApi.request=async()=>({status:'normal',data:{items,next_cursor:'more'}});
        await renderGeneratedFeed();
        const first=$('pulseSignalList').firstChild;
        mobileApi.request=async()=>{throw Error('offline')};
        await renderGeneratedFeed(true);
        if (!first.isConnected) throw Error('自动刷新失败清空了列表');
        let finish;
        mobileApi.request=()=>new Promise(resolve=>{finish=resolve});
        const late=renderGeneratedFeed(true);
        $('appBody').scrollTop=250;
        finish({status:'normal',data:{items:[]}});
        await late;
        if (!first.isConnected || canRefreshFeed()) throw Error('阅读位置丢失');
        $('appBody').scrollTop=0;
        mobileApi.request=async()=>({status:'normal',data:{items:[{id:'later',title:'下一页'}]}});
        await $('pulseSignalList').querySelector('list-tail').load();
        if (canRefreshFeed()) throw Error('已翻页列表不应自动重置');
      } finally { mobileApi.request=original; }
    }""")
    result = page.evaluate("""async () => {
      switchTab('pulse');
      await renderGeneratedFeed();
      const original=mobileApi.request, Observer=window.IntersectionObserver, batches=[];
      Object.defineProperty(mobileApi,'demo',{get:()=>false, configurable:true});
      let stopped=false;
      window.IntersectionObserver=class {
        constructor(callback) { this.fire=entries=>callback(entries,this); }
        observe() {}
        unobserve() {}
        disconnect() { stopped=true; }
      };
      try {
        mobileApi.request=async(path,opts={})=>{
          if(path==='/feed')return {data:{items:[{id:'test',title:'阅读测试'}]}};
          if(path==='/me/events'){batches.push(opts.body.events);return {data:{}};}
          return original(path,opts);
        };
        await renderGeneratedFeed();
        const observer=homeViews;
        const entries=Array.from({length:52},(_,i)=>({
          target:{dataset:{impressionId:'item-'+i}},intersectionRatio:i===0?0.4:0.5
        }));
        observer.fire(entries);
        switchTab('profile');
        observer.fire(entries);
        return {stopped, sizes:batches.map(b=>b.length), ids:batches.flat().map(e=>e.doc_id),
          valid:batches.flat().every(e=>e.kind==='impression' && e.event_id)};
      } finally {
        window.IntersectionObserver=Observer;
        mobileApi.request=original;
      }
    }""")
    assert result["stopped"] and result["valid"] and result["sizes"] == [50, 1]
    assert result["ids"] == [f"item-{i}" for i in range(1, 52)]
    page.reload()


def verify_late_root_response(page):
    page.evaluate(FIXTURES)
    page.evaluate("""async () => {
      switchTab('pulse');
      await renderGeneratedFeed();
      window.rootJobCalls=0;window.releaseFeed=null;
      const original=mobileApi.request;
      mobileApi.request=async(path,options={})=>{
        if(path==='/feed') return await new Promise(resolve=>{releaseFeed=()=>{
          if(!options.signal.aborted) throw Error('离开首页未取消快讯请求');
          resolve({status:'normal',data:{items:[]}});
        };});
        if(path==='/topics') {rootJobCalls++;return {data:{live_topics:[{topic_id:'pending-topic',title:'后台专题',
          latest_job:{job_id:'pending-report',status:rootJobCalls>=3?'failed':'queued'}}]}};}
        return original(path,options);
      };
      window.pendingFeed = renderGeneratedFeed();
      state.topicView='mine';switchTab('topics');
    }""")
    page.wait_for_function('() => rootJobCalls>=2 && releaseFeed!==null')
    page.evaluate('async () => { releaseFeed(); await pendingFeed; }')
    assert page.evaluate("homeViews === null && $('pulseSignalList').innerText.includes('加载快讯')")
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
          window.stageOnly = options?.params?.stage_only;
          if(progressOffline) throw Error('offline');
          return {data:{...progressFixture}};
        }
        return original(path,options);
      };
      openContentPanel('任务进度');showTaskSubmitted(progressFixture,'brief');
    }""")
    page.get_by_text('正在排队，等待开始处理', exact=True).wait_for()
    assert page.evaluate('stageOnly') is True
    assert page.locator('.processing-spinner').evaluate("e=>getComputedStyle(e).animationName") == 'none'
    page.emulate_media(reduced_motion='no-preference')
    assert page.locator('.processing-spinner').evaluate("e=>getComputedStyle(e).animationName") == 'processing-turn'
    before = page.locator('.processing-spinner').evaluate("e=>getComputedStyle(e).transform")
    page.wait_for_function("prev=>getComputedStyle(document.querySelector('.processing-spinner')).transform!==prev", arg=before, timeout=3000)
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

    # Cancel outstanding reads, even when the transport delivers a late response.
    page.evaluate("""()=>{
      const original=mobileApi.request;
      mobileApi.request=(path,options)=>{
        if(path==='/jobs') return new Promise(resolve=>{
          window.historySignal=options.signal; window.finishHistory=resolve;
        });
        if(path==='/jobs/progress-test/status') return new Promise(resolve=>{
          window.stageSignal=options.signal; window.finishOldProgress=resolve;
        });
        return original(path,options);
      };
      openContentJobs();
      openContentPanel('任务进度');showTaskSubmitted(progressFixture);
      finishHistory({data:[]});
      openSubscriptionManager();finishOldProgress({data:{status:'succeeded',result_id:'layout-test'}});
      mobileApi.request=original;
    }""")
    assert page.evaluate('historySignal.aborted && stageSignal.aborted')
    assert page.locator('#contentTitle').inner_text() == '订阅管理'
    assert page.locator('.processing-result').count() == 0
    page.evaluate('closeContentPanel()')
    page.emulate_media(reduced_motion='reduce')


def verify_resume_topic(page):
    page.evaluate(FIXTURES)
    page.evaluate("""()=>{
      const request = mobileApi.request;
      window.recipeReply = {status:'normal',data:{result:{recipe_id:'sample',suggested_topic_name:'专题样稿',
        recipe:{objective:'跟踪研究进展',questions:['研究方向']},dry_run_preview:{status:'normal',matched_cards:3}}}};
      window.reads = 0;
      mobileApi.request = async (path, options) => {
        if (path==='/jobs') return {data:[{job_id:'sample',kind:'compile',status:'succeeded'}]};
        if (path==='/jobs/sample') {
          reads++;
          if (reads===1) return new Promise(resolve=>{window.resumeSignal=options.signal;window.finishResume=resolve});
          if (reads===2) throw Error('暂时离线');
          return recipeReply;
        }
        if (path==='/topics/mcp-compile') {
          window.previewSignal=options.signal;
          return {status:'normal',data:{job_id:'sample'}};
        }
        if (path==='/topics/mcp-create') {
          window.savedRecipe=options.body;
          throw Error('保存暂不可用');
        }
        if (path==='/jobs/sample/status') return new Promise(resolve=>{
          window.compileSignal=options.signal; window.finishCompile=resolve;
        });
        return request(path,options);
      };
      openContentJobs();
    }""")
    resume = page.get_by_role('button', name='继续保存专题', exact=True)
    resume.evaluate("button=>{button.click();button.click()}")
    assert resume.is_disabled() and page.evaluate('reads') == 1
    page.evaluate("closeContentPanel();finishResume(recipeReply)")
    assert page.evaluate("resumeSignal.aborted && !state.recipe")
    page.evaluate("openContentJobs()")
    resume.click()
    assert resume.is_enabled() and page.evaluate('reads') == 2
    resume.click()
    page.locator('#mcpBuilderOverlay.open').wait_for()
    assert page.locator('#topicName').input_value() == '专题样稿'
    assert page.locator('#mcpRecipeBox').inner_text() == '研究方向'
    assert page.locator('#createTopicButton').is_enabled()
    page.locator('#createTopicButton').click()
    assert page.evaluate('savedRecipe.recipe_id') == 'sample'
    assert page.evaluate('savedRecipe.topic_name') == '专题样稿'
    assert page.locator('#createTopicButton').is_enabled()
    page.locator('#compileButton').click()
    page.wait_for_function('!!window.compileSignal')
    page.locator('#mcpPromptInput').fill('改为新的研究方向')
    page.evaluate("finishCompile({data:{status:'succeeded'}})")
    assert page.evaluate("previewSignal.aborted && compileSignal.aborted && !state.recipe && reads===3")
    assert page.locator('#createTopicButton').is_disabled()
    page.evaluate('closeMcpBuilder()')


def verify_legacy_webview_login(page, origin):
    page.add_init_script("""(() => {
      let loginAttempts = 0;
      localStorage.setItem('bioradar.lastOrigin', JSON.stringify('http://127.0.0.1:18765'));
      window.AndroidMobile = {
        apiOrigin: () => 'https://radar.jsbpia-ss.com',
        request(id, base, route) {
          const envelope = {status:'normal', data:{items:[]}};
          if (route === '/api/v1/mobile/auth/login') {
            window.loginOrigin = base;
            envelope.data = {token:'test-only', user:{display_name:'兼容性测试'}};
            if (++loginAttempts === 1) delete envelope.status;
          }
          queueMicrotask(() => window.bioNativeReply(id, {status:200, body:JSON.stringify(envelope)}));
        }
      };
    })();""")
    page.goto(origin)
    page.wait_for_function("typeof mobileApi !== 'undefined'")
    assert page.evaluate("typeof AndroidMobile?.request === 'function' && typeof Object.hasOwn === 'undefined'")
    assert page.locator('#apiAddress').count() == 0
    page.locator('#username').fill('legacy-test')
    page.locator('#password').fill('test-password')
    page.locator('#connectButton').click()
    page.get_by_text('服务返回的数据与移动端接口约定不一致。', exact=True).wait_for()
    assert not page.evaluate('mobileApi.connected')
    assert page.locator('#password').input_value() == ''
    page.locator('#password').fill('test-password')
    page.locator('#connectButton').click()
    page.locator('#settingsOverlay').wait_for(state='hidden')
    assert page.evaluate('mobileApi.account') == '兼容性测试'
    assert page.evaluate('window.loginOrigin') == 'https://radar.jsbpia-ss.com'
    ids = page.evaluate('[requestUuid(), requestUuid()]')
    assert len(set(ids)) == 2
    assert all(re.fullmatch(r'[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}', value) for value in ids)


def verify_saved_login(browser, origin):
    for kind in ("local", "campus"):
        page = browser.new_page()
        try:
            page.add_init_script("""(() => {
              const reply = (id, status, data) => queueMicrotask(() =>
                window.bioNativeReply(id, {status, body:JSON.stringify({status:'normal',data})}));
              const local = location.search === '?local';
              window.AndroidMobile = {
                apiOrigin: ()=>'https://radar.jsbpia-ss.com',
                campusOrigin: ()=>'https://campus-app.test',
                campusRestore: id => reply(id,200,{local_session:local, token:'saved-fixture',
                  expires_at:Math.floor(Date.now()/1000)+600, user:{user_id:'test',name:'已保存用户'},
                  capabilities:{generated_content:true}}),
                clearSavedSession: ()=>{window.cleared = true;},
                request(id,base,route) {
                  if(route.endsWith('/expired')) return reply(id,401,{});
                  if(route.endsWith('/denied')) return reply(id,403,{});
                  window.restoredOrigin=base;
                  reply(id,200,{items:[]});
                }
              };
            })();""")
            page.goto(origin + "/?" + kind)
            page.wait_for_function("mobileApi.connected && window.restoredOrigin")
            assert page.evaluate("mobileApi.campusActive") == (kind == "campus")
            assert page.evaluate("window.restoredOrigin") == (
                "https://campus-app.test" if kind == "campus" else "https://radar.jsbpia-ss.com")
            assert not page.locator("#settingsOverlay").is_visible()
            assert not page.evaluate("JSON.stringify(localStorage).includes('saved-fixture')")
            page.evaluate("mobileApi.request('/denied').catch(()=>{})")
            assert page.evaluate("mobileApi.connected && !window.cleared")
            page.evaluate("mobileApi.request('/expired').catch(()=>{})")
            page.locator('#connectButton').wait_for()
            assert page.evaluate("!mobileApi.connected && window.cleared")
            assert "演示" not in page.locator('#settingsOverlay').inner_text()
        finally:
            page.close()


def verify_campus_login(browser, origin):
    page = browser.new_page()
    try:
        page.add_init_script("""(() => {
          const reply = (id, status, data) => setTimeout(() => window.bioNativeReply(id, {
            status, body:JSON.stringify({status:'normal',data})
          }),0);
          window.AndroidMobile = {
            apiOrigin:()=>'https://radar.jsbpia-ss.com',
            campusOrigin:()=>'https://campus-app.test', campusRestore:id=>reply(id,204),
            campusLogin:(id,user,password,code)=>{
              if(!code) {
                setTimeout(()=>window.bioNativeReply(id,{status:409,captcha:'data:image/png;base64,AAAA'}),0);
                return;
              }
              window.schoolBridgeCalled = user==='123456' && password==='fixture-password' && code==='A123';
              reply(id,200,{token:'app-fixture-token',expires_at:Math.floor(Date.now()/1000)+900,
                user:{user_id:'cpu:123456',name:'校园测试用户'},capabilities:{generated_content:true}});
            },
            campusLogout:id=>reply(id,200,{ok:true}), setMediaSession:()=>'',
            request:(id,base,route)=>reply(id,200,{items:[]})
          };
        })();""")
        page.goto(origin)
        school = page.get_by_role("button", name="校园账号登录")
        school.wait_for()
        page.locator(".login-brand img").evaluate("image => image.decode()")
        assert "login-art.webp" in page.locator(".login-brand").evaluate("e => getComputedStyle(e).backgroundImage")
        assert not page.locator("#apiAddress").is_visible()
        page.locator("#username").fill("123456")
        page.locator("#password").fill("fixture-password")
        school.click()
        page.locator("#campusCode").wait_for()
        assert page.locator("#password").input_value() == ""
        assert page.locator("#campusChallengeImage").get_attribute("src").startswith("data:image/png;base64,")
        page.locator("#password").fill("fixture-password")
        page.locator("#campusCode").fill("A123")
        school.click()
        page.locator("#settingsOverlay").wait_for(state="hidden")
        assert page.evaluate("mobileApi.campusActive")
        assert page.evaluate("window.schoolBridgeCalled")
        assert page.locator("#password").input_value() == ""
        assert not page.evaluate("JSON.stringify(localStorage).includes('app-fixture-token')")
        page.evaluate("openSettings()")
        logout = page.get_by_role("button", name="退出校园登录")
        logout.click()
        logout.wait_for(state="hidden")
        assert not page.evaluate("mobileApi.campusActive")
    finally:
        page.close()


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
    page.evaluate("async()=>{await mobileApi.connect('test','test');closeSettings();}")
    for code in (401, 403, 404):
        response_status[0] = code
        error = page.evaluate("""async()=>{
          try { await mobileApi.request('/jobs/error-test/status'); }
          catch(e) { return {status:e.httpStatus,retryable:e.retryable}; }
        }""")
        assert error == {'status': code, 'retryable': False}, error
        if code == 401:
            page.locator('#connectButton').wait_for()
            assert not page.evaluate("mobileApi.connected")
            page.evaluate("async()=>{await mobileApi.connect('test','test');closeSettings();}")
            continue
        page.evaluate("openContentPanel('任务进度');showTaskSubmitted({job_id:'error-test'});")
        page.get_by_text('无法查询任务进度', exact=True).wait_for()
        assert page.locator('.processing-spinner').count() == 0
        if code == 403:
            assert page.locator('#contentBody').get_by_role('button', name='前往配置', exact=True).is_visible()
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


def verify_nickname_entry(page, output):
    page.set_viewport_size({"width": 390, "height": 820})
    page.reload()
    page.evaluate(FIXTURES)
    page.evaluate("""() => {
      const original=mobileApi.request;
      window.testAccount='test-user-a';
      window.testNicknames={};
      window.facultyStatus=404;
      Object.defineProperties(mobileApi,{
        accountId:{get:()=>testAccount,configurable:true},
        account:{get:()=>'测试账号',configurable:true},
        readerActions:{get:()=>true,configurable:true}
      });
      mobileApi.request=async(path,options={})=>{
        if (path==='/me/profile') {
          if (options.body) testNicknames[testAccount]=options.body.nickname;
          return {data:{nickname:testNicknames[testAccount]||'',affiliations:[],searches:[]}};
        }
        if (path==='/faculty/overview') throw Object.assign(Error('Unavailable'),{httpStatus:facultyStatus});
        return original(path,options);
      };
      refreshConnection();
    }""")
    cards = page.locator('.situation-banner')
    assert cards.count() == 4
    for nickname in ['郝海平', '孙春萌', '钱海', '郝海平老师']:
        if nickname == '郝海平老师':
            page.evaluate("Object.defineProperty(mobileApi,'facultyAccess',{get:()=>true,configurable:true})")
        page.locator('#nav-profile').click()
        page.locator('#tab-profile').get_by_role('button', name='编辑资料', exact=True).click()
        page.locator('#profileDisplayName').fill(nickname)
        page.get_by_role('button', name='保存', exact=True).click()
        page.locator('#contentOverlay').wait_for(state='hidden')
        page.locator('#nav-pulse').click()
        if nickname == '郝海平老师':
            assert cards.count() == 4
            continue
        assert cards.count() == 5
        assert '教师教学科研全景' in cards.last.inner_text()
        page.locator('.situation-dot[aria-label="教师教学科研全景"][aria-pressed=true]').wait_for(timeout=3000)
        if nickname == '郝海平':
            page.locator('#homeSituation').screenshot(path=str(output / 'faculty-nickname.png'))
            cards.last.click()
            page.get_by_text('教师数据服务尚未上线', exact=False).wait_for()
            page.evaluate('facultyStatus=403')
            page.locator('#contentBody').get_by_text('重试').click()
            page.get_by_text('当前显示昵称不在查看名单中', exact=False).wait_for()
            page.evaluate('bioBack()')
            page.evaluate("() => {testAccount='test-user-b';refreshConnection()}")
            assert cards.count() == 4
            page.evaluate("""async () => {
              testAccount='test-user-a';
              mobileApi.writeLocal(profileKey('name'),'');
              refreshConnection();
              await syncReaderProfile();
            }""")
            assert cards.count() == 5


def verify_faculty_and_directory(page, output):
    page.goto(page.url)
    page.evaluate(FIXTURES)
    page.evaluate("""() => {
      window.allowed=true;
      Object.defineProperty(mobileApi,'facultyAccess',{get:()=>allowed,configurable:true});
      const original=mobileApi.request;
      const maxima=Object.fromEntries(facultyMetrics.map(([k],i)=>[k,(i+1)*127.52]));
      const scores=[[.86,.46,.72,.51,.63,.89,.52,.64,.76,.81],[.52,.92,.56,.78,.89,.42,.71,.68,.49,.51]];
      const values=scores.map(row=>Object.fromEntries(facultyMetrics.map(([k],i)=>[k,row[i]*maxima[k]])));
      Object.assign(values[0],{total_contract:1170,h_contract:70,v_contract:1100,total_receipt:400,h_receipt:30,v_receipt:370});
      Object.assign(values[1],{total_contract:12300,h_contract:12000,v_contract:300,total_receipt:80,h_receipt:80,v_receipt:0});
      Object.assign(maxima,{total_contract:12300,total_receipt:400});
      const totals=Object.fromEntries(facultyMetrics.map(([k])=>[k,values[0][k]+values[1][k]]));
      const people=['示例甲','示例乙'].map((name,i)=>({id:String(i),name,department:'示例学院',
        majors:['药剂学'],rank:i+1,values:values[i],
        percentiles:Object.fromEntries(facultyMetrics.slice(0,6).map(([k],j)=>[k,scores[i][j]*100]))}));
      for (const p of people) p.radar_scores={...p.percentiles};
      people[0].radar_scores.total_contract=56.24;
      people[1].radar_scores.total_contract=100;
      people[0].portrait='data:image/svg+xml,'+encodeURIComponent(
        '<svg xmlns="http://www.w3.org/2000/svg" width="36" height="36" fill="#457da8">'+
        '<circle cx="18" cy="13" r="7"/><circle cx="18" cy="35" r="13"/></svg>');
      window.noticeOwner='account-a';
      Object.defineProperty(mobileApi,'accountId',{get:()=>noticeOwner,configurable:true});
      window.messages=[{notice_id:'one',title:'你的定制专题已生成',summary:'药物递送技术与临床转化进展',read:false}];
      window.deleteSupport=false;
      window.deleteCalls=0;
      window.syncFailed=true;
      mobileApi.request=async(path,options={})=>{
        if (path==='/notifications') return {total:messages.length,data:{items:messages,can_dismiss:deleteSupport}};
        if (path==='/notifications/read') return {data:{updated:1}};
        if (path==='/notifications/one/dismiss' || path==='/notifications/dismiss') {
          deleteCalls++;
          if (syncFailed) throw Error('服务器未响应');
          messages=[]; return {data:{deleted:true}};
        }
        if (path!=='/faculty/overview') return original(path,options);
        if (!options.params?.portraits) throw Error('未请求本页头像');
        const q=options.body;
        if (q.selected.length && window.delayFaculty) await new Promise(resolve=>{window.finishFaculty=resolve;});
        if (q.search==='示例') {
          const many=Array.from({length:42},(_,i)=>({...people[0],id:String(i),name:'示例'+(i+1),rank:i+1}));
          return {data:{count:42,departments:['示例学院'],majors:['药剂学'],matches:42,
            items:many.slice((q.page-1)*20,q.page*20),totals,maxima,selected:q.selected.map(id=>many[Number(id)])}};
        }
        const items=people.filter(p=>p.name.includes(q.search));
        return {data:{count:2,departments:['示例学院'],majors:['药剂学'],items,matches:items.length,
          totals,maxima,selected:q.selected.map(id=>people[Number(id)])}};
      };
      refreshConnection();
    }""")
    assert page.locator('.situation-banner').count() == 5
    page.locator('.situation-banner').last.click()
    page.locator('.faculty-row').first.wait_for()
    assert page.locator('#inAppNotice').is_hidden()
    assert page.evaluate("""() => [null,0,99.99,100,125,999,1000,1250,9990,10000,12500,-100]
        .map(v=>facultyDisplay(v,'万元').join(''))""") == [
        '—','0万元','99.99万元','1百万元','1.25百万元','9.99百万元','1千万元','1.25千万元',
        '9.99千万元','1亿元','1.25亿元','-1百万元']
    assert page.evaluate("facultyDisplay(10000,'学时').join('')") == '10,000学时'
    assert page.locator('.faculty-grid > div').all_text_contents()[-2:] == ['合同＋立项1.35亿元', '到账合计4.8百万元']
    page.wait_for_function("document.querySelector('.faculty-row img.faculty-avatar')?.naturalWidth > 0")
    assert page.locator('.faculty-row').nth(1).locator('.faculty-avatar').inner_text() == '示'
    page.locator('.faculty-row img.faculty-avatar').evaluate("el=>el.dispatchEvent(new Event('error'))")
    assert page.locator('.faculty-row').first.locator('span.faculty-avatar').inner_text() == '示'
    for width in (320, 360, 412):
        page.set_viewport_size({"width": width, "height": 760})
        assert page.locator('#contentBody').evaluate('el=>el.scrollWidth<=el.clientWidth')
    page.screenshot(path=str(output / "faculty-overview.png"))
    choose(page, page.locator('[aria-label="排序指标"]'), 'total_contract')
    assert page.locator('.faculty-row b').all_text_contents() == ['1.17千万元', '1.23亿元']
    assert page.locator('[aria-label="排序指标"]').inner_text() == '合同＋立项'
    page.locator('.faculty-rows').screenshot(path=str(output / 'faculty-ranking.png'))
    choose(page, page.locator('[aria-label="排序指标"]'), 'achievement')
    page.locator('.faculty-row').first.click()
    page.locator('.faculty-profile').wait_for()
    radar = page.locator('.faculty-profile svg')
    axis_labels = ['成果', '本专科', '研究生', '指导辅助', '合同＋立项', '到账']
    assert radar.locator('text').all_text_contents() == axis_labels
    assert page.locator('.faculty-radar-title').inner_text() == '六维表现'
    assert radar.locator('circle').count() == 6
    assert abs(float(radar.locator('circle').nth(4).get_attribute('cy')) - (130 + 42 * .5624)) < .001
    assert page.evaluate("""() => {
      const chart=facultyRadar([{name:'示例',percentiles:{achievement:0,undergrad:100}}]);
      const dots=chart.querySelectorAll('circle');
      return dots[0].getAttribute('fill')!=='white' && dots[2].getAttribute('fill')==='white'
        && !chart.textContent.includes('%') && chart.getAttribute('aria-label').includes('本专科100%')
        && facultyRadar([{name:'示例',values:{}}]).textContent.includes('暂不可用');
    }""")
    page.locator('.faculty-dashboard input').fill('乙')
    page.locator('.faculty-row').nth(1).wait_for(state="detached")
    page.locator('.faculty-row').click()
    page.locator('.faculty-person').nth(1).wait_for()
    assert radar.locator('circle').count() == 12
    assert radar.locator('text').all_text_contents() == axis_labels
    assert '示例甲合同＋立项56.24分' in radar.get_attribute('aria-label')
    assert '示例乙合同＋立项100分' in radar.get_attribute('aria-label')
    assert abs(float(radar.locator('circle').nth(10).get_attribute('cy')) - 172) < .001
    assert page.locator('.faculty-profile tbody tr').nth(4).locator('td').all_text_contents() == [
        '1.17千万元', '1.23亿元']
    assert page.locator('.faculty-profile tbody tr').nth(5).locator('td').all_text_contents() == [
        '4百万元', '80万元']
    for width in (320, 360, 412):
        page.set_viewport_size({"width": width, "height": 760})
        assert page.locator('#contentBody').evaluate('el=>el.scrollWidth<=el.clientWidth')
    page.locator('.faculty-profile table').screenshot(path=str(output / 'faculty-amounts.png'))
    page.locator('.faculty-dashboard input').blur()
    page.locator('.faculty-profile').evaluate("el=>el.scrollIntoView({block:'start'})")
    page.screenshot(path=str(output / "faculty-compare.png"))
    # A comparison is one detail view, even after searching for a second person.
    assert page.evaluate("window.bioBack()")
    assert page.locator('#contentTitle').inner_text() == '教师教学科研全景'
    assert page.locator('.faculty-profile').count() == 0
    assert page.locator('.faculty-dashboard input').input_value() == ''
    assert page.locator('.faculty-row').count() == 2
    choose(page, page.locator('[aria-label="主属院部"]'), '示例学院')
    choose(page, page.locator('[aria-label="专业"]'), '药剂学')
    choose(page, page.locator('[aria-label="统计期间"]'), '2026')
    choose(page, page.locator('[aria-label="排序指标"]'), 'total_receipt')
    page.locator('.faculty-dashboard input').fill('示例')
    page.locator('.faculty-rows').get_by_text('下一页').click()
    chosen = page.locator('.faculty-row').filter(has_text='示例32')
    assert chosen.locator('img.faculty-avatar').count() == 1
    chosen.evaluate("el=>el.scrollIntoView({block:'center'})")
    scroll_top = page.locator('#contentBody').evaluate("el=>el.scrollTop")
    assert scroll_top > 0
    chosen.click()
    page.locator('.faculty-person').wait_for()
    assert page.locator('#contentTitle').inner_text() == '教师画像'
    page.locator('#contentOverlay .content-back').click()
    assert page.locator('#contentTitle').inner_text() == '教师教学科研全景'
    assert page.locator('.faculty-dashboard input').input_value() == '示例'
    assert page.locator('.faculty-dashboard .choice-trigger').evaluate_all('els=>els.map(el=>el.value)') == [
        '示例学院', '药剂学', '2026', 'total_receipt']
    assert page.locator('.faculty-rows').get_by_text('2 / 3').count() == 1
    assert abs(page.locator('#contentBody').evaluate('el=>el.scrollTop') - scroll_top) < 2
    assert chosen.get_attribute('aria-pressed') == 'false'
    page.screenshot(path=str(output / 'faculty-return.png'))
    # Back before the request completes must not reopen the detail on response.
    page.evaluate('window.delayFaculty=true')
    chosen.click()
    assert page.evaluate("window.bioBack()")
    page.evaluate("window.finishFaculty()")
    assert page.locator('.faculty-profile').count() == 0
    assert chosen.is_visible()
    assert page.evaluate("window.bioBack()")
    assert page.locator('#contentOverlay.open').count() == 0
    page.locator('.situation-banner').last.click()
    page.locator('.faculty-row').first.wait_for()
    page.evaluate("() => {allowed=false;refreshConnection()}")
    assert page.locator('.situation-banner').count() == 4
    assert page.locator('.faculty-dashboard').count() == 0
    titles = page.evaluate("""() => {
      const target = node('section');
      renderDirectory(target,[pinnedMultiTarget,{label:'罕见病监管动态',topic_id:'rare'}],
        ['ADC','江苏重点药企与区域对标','GLP-1'].map((title,i)=>({title,topic_id:'host'+i,hosted:true})));
      return [...target.querySelectorAll('strong,h2')].map(e=>e.textContent);
    }""")
    assert titles == ['多靶标前沿追踪','罕见病监管动态','雷达追踪','ADC','江苏重点药企与区域对标','GLP-1'], titles
    page.evaluate("openNotifications()")
    row = page.locator('.document-notification')
    row.wait_for()
    row.hover()
    page.mouse.down()
    page.mouse.move(30, 380)
    page.mouse.up()
    page.wait_for_timeout(600)
    assert row.count() == 1
    # A WebView touch release can click the backdrop instead of the original row.
    touch = page.context.new_cdp_session(page)
    touch.send('Emulation.setTouchEmulationEnabled', {'enabled': True})
    try:
        box = row.bounding_box()
        touch.send('Input.dispatchTouchEvent', {'type': 'touchStart', 'touchPoints': [
            {'x': box['x'] + 60, 'y': box['y'] + 28}]})
        page.wait_for_timeout(760)
        touch.send('Input.dispatchTouchEvent', {'type': 'touchEnd', 'touchPoints': []})
        page.wait_for_timeout(180)
        assert page.locator('#noticeDeleteSheet.open').is_visible()
        page.locator('#noticeKeep').click()
    finally:
        touch.send('Emulation.setTouchEmulationEnabled', {'enabled': False})
        touch.detach()
    for action in ['cancel', 'back', 'outside', 'delete']:
        row.hover()
        page.mouse.down()
        page.wait_for_timeout(680)
        page.mouse.up()
        sheet = page.locator('#noticeDeleteSheet.open')
        sheet.wait_for(timeout=2000)
        assert sheet.locator('p').count() == 1 and sheet.locator('#noticeDeleteSummary').is_visible()
        if action == 'cancel':
            page.screenshot(path=str(output / "notice-delete.png"))
            page.locator('#noticeKeep').click()
        elif action == 'back':
            page.evaluate("window.bioBack()")
        elif action == 'outside':
            sheet.click(position={"x":20,"y":40})
        else:
            page.locator('#noticeRemove').click()
        assert sheet.count() == 0
        if action != 'delete':
            assert row.count() == 1
    row.wait_for(state="detached", timeout=3000)
    assert page.locator('#notificationDot').is_hidden()
    assert page.evaluate("deleteCalls") == 0
    page.evaluate("openNotifications()")
    assert row.count() == 0
    page.evaluate("async () => { noticeOwner='account-b'; await openNotifications(); }")
    assert row.count() == 1
    page.evaluate("async () => { noticeOwner='account-a'; deleteSupport=true; await refreshInAppNotifications(); await openNotifications(); }")
    assert row.count() == 0
    assert page.evaluate("deleteCalls") == 1
    page.evaluate("async () => {syncFailed=false; await refreshInAppNotifications()}")
    assert page.evaluate("deleteCalls === 2 && !messages.length && !pendingNoticeIds(noticeStorageKey()).size")
    # Current servers delete directly. Failure leaves a retryable row, even without local storage.
    page.evaluate("""async () => {
      messages=[{notice_id:'one',title:'直接删除',read:false}];
      window.originalWrite=mobileApi.writeLocal;
      mobileApi.writeLocal=()=>{throw Error('本机存储不可用')};
      syncFailed=true;
      await openNotifications();
    }""")
    row.locator('button').press('Delete')
    page.locator('#noticeRemove').click()
    assert page.locator('#toast').inner_text() == '服务器未响应'
    assert row.count() == 1 and page.evaluate("deleteCalls===3 && messages.length===1")
    page.evaluate("syncFailed=false")
    row.locator('button').press('Delete')
    page.locator('#noticeRemove').click()
    row.wait_for(state='detached', timeout=3000)
    assert page.evaluate("deleteCalls===4 && !messages.length && !pendingNoticeIds(noticeStorageKey()).size")
    page.evaluate("mobileApi.writeLocal=originalWrite")
    page.evaluate("""async () => {
      const key = noticeStorageKey(), original = mobileApi.request, calls = [];
      let release;
      const blocked = new Promise(resolve => { release = resolve; });
      mobileApi.writeLocal(key, ['gone','second']);
      mobileApi.request = async (path,options) => {
        calls.push([path,...options.body.notice_ids]);
        await blocked;
        return {data:{deleted:true}};
      };
      try {
        const first = syncNoticeDeletes(key, pendingNoticeIds(key), true, []);
        const second = syncNoticeDeletes(key, pendingNoticeIds(key), true, []);
        mobileApi.writeLocal(key, ['gone','second','added-later']);
        release();
        await Promise.all([first, second]);
        if (calls.length !== 1 || calls[0].join() !== '/notifications/dismiss,gone,second'
            || [...pendingNoticeIds(key)].join() !== 'added-later') throw Error('删除重试队列异常');
      } finally {
        mobileApi.request = original;
        mobileApi.writeLocal(key, []);
      }
    }""")


def main():
    # Browser fixtures bypass WebView's allowlist, so verify packaged entry resources too.
    html = (ROOT / 'app/src/main/assets/index.html').read_text('utf-8')
    native = (ROOT / 'app/src/main/java/cn/bioradar/mobile/MainActivity.java').read_text('utf-8')
    allowed = set(re.findall(r'"(/[^"\s]+)",\s*"(?:application/javascript|text/css)"', native))
    references = re.findall(r'(?:src|href)="([^"\s]+\.(?:js|css))"', html)
    assert all('/'+path in allowed for path in references), 'Native WebView must serve every entry script/style'
    manifest = (ROOT / 'app/src/main/AndroidManifest.xml').read_text('utf-8')
    assert '.ReportPdfActivity' in manifest and '.ReportPdfProvider' in manifest
    assert 'android:grantUriPermissions="true"' in manifest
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
            context.add_init_script("delete Object.hasOwn; delete Array.prototype.at; delete Crypto.prototype.randomUUID;")
            origin = f"http://127.0.0.1:{server.server_port}"
            verify_saved_login(browser, origin)
            verify_campus_login(browser, origin)
            errors = []
            legacy_page = context.new_page()
            legacy_page.on("pageerror", lambda error: errors.append(str(error)))
            verify_legacy_webview_login(legacy_page, origin)
            legacy_page.close()
            page = context.new_page()
            page.on("pageerror", lambda error: errors.append(str(error)))
            page.goto(origin)
            page.wait_for_function("typeof renderGeneratedFeed === 'function'")
            for width in (320, 360, 412):
                verify(page, width, output)
                verify_profile_navigation(page, width, output)
                verify_library(page, width, output)
                verify_reader_topics(page, width, output)
            verify_home_evidence(page)
            verify_image_limits(page)
            verify_pinned_topic(page)
            verify_topic_polling(page)
            verify_hosted_topics(page, output)
            verify_ask_indicator(page, output)
            verify_hosted_ask(page)
            verify_citation_folding(page)
            verify_request_reuse(page)
            verify_ask_reconnect(page)
            verify_keyword_search(page, output)
            verify_search_retry_and_pagination(page)
            verify_notifications(page)
            verify_notification_paging(page)
            verify_schedule(page)
            verify_anonymous_navigation(page)
            verify_article_images(page, output)
            verify_feed_events(page)
            verify_late_root_response(page)
            verify_processing(page, output)
            verify_resume_topic(page)
            verify_account_reading(page, output)
            verify_calendar_originals(page, output)
            verify_brief_withdrawal(page)
            page.reload()
            verify_reader_tools(page, output)
            verify_nickname_entry(page, output)
            verify_faculty_and_directory(page, output)
            values = page.evaluate("""[
              readerTime('2026-12-09T18:00:00Z'),readerTime('2026-12-09 16:10'),readerTime('bad-date'),
              eventWindowLabel({start:'2026-12-09T16:00:00Z',end:'2026-12-10T16:00:00Z'}),
              eventWindowLabel({start:'2026-12-10T01:00:00+08:00',end:'2026-12-10T02:00:00+08:00'})
            ]""")
            assert values == ["2026-12-10 02:00", "2026-12-09 16:10", "", "2026-12-10（北京时间）",
                              "2026-12-10 01:00 至 2026-12-10 02:00（北京时间，不含结束时刻）"], values
            verify_legacy_lists(page)
            error_page = context.new_page()
            error_page.on("pageerror", lambda error: errors.append(str(error)))
            error_page.goto(origin)
            error_page.wait_for_function("typeof renderGeneratedFeed === 'function'")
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
