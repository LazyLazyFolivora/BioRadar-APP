"""Validate editorial snapshot semantics and exercise the actual dashboard UI."""
import json
from pathlib import Path
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
import threading
import sys
import tempfile
import time

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
ASSETS = ROOT / "app/src/main/assets"
sys.path.insert(0, str(ROOT / 'backend'))
from fastapi import FastAPI
from fastapi.testclient import TestClient
from radar_backend.config import Settings
from radar_backend.dashboard import DashboardStore, DashboardUpdate, dashboard_router


class QuietHandler(SimpleHTTPRequestHandler):
    def do_GET(self):
        if self.path.startswith('/api/v1/mobile/radar/dashboard'):
            result = self.server.api_client.get(self.path)
            self.send_response(result.status_code)
            self.send_header('Content-Type', 'application/json')
            self.send_header('Cache-Control', 'no-store')
            self.end_headers()
            self.wfile.write(result.content)
            return
        super().do_GET()

    def log_message(self, *_args):
        pass


def check_data():
    data = json.loads((ROOT / "backend/config/dashboard.json").read_text(encoding="utf-8"))
    boards = {b["id"]: b for b in data["boards"]}
    assert [len(boards[k]["records"]) for k in ["cn1", "cn2", "combo", "fda"]] == [247, 173, 70, 238]
    for b in boards.values():
        ids = {r["id"] for r in b["records"]}
        assert len(ids) == len(b["records"])
        for p in b["panels"]:
            for series in p.get("series", []):
                assert len(series["values"]) == len(p["categories"])
                assert all(isinstance(v, (int, float)) for v in series["values"]), p["title"]
            for group in p.get("drill", []):
                assert set(group) <= ids
            if p.get("drill") and p["kind"] in {"map", "donut", "rank"}:
                assert [len(set(g)) for g in p["drill"]] == p["series"][0]["values"], p["title"]
    cn1 = boards["cn1"]["panels"][0]
    assert [sum(s["values"][i] for s in cn1["series"]) for i in range(6)] == [31, 14, 40, 48, 76, 38]
    cn2 = boards["cn2"]["panels"][2]
    assert sum(sum(s["values"]) for s in cn2["series"]) == 235  # annual counts are not cross-year distinct
    region = boards["combo"]["panels"][1]
    assert dict(zip(region["categories"], region["series"][0]["values"])) == {"国内": 22, "境外": 48}
    graph = boards["combo"]["panels"][2]
    assert len(graph["nodes"]) == 48 and len(graph["edges"]) == 34
    for e in graph["edges"]:
        assert len(set(e["ids"])) == e["count"]
    fda = boards["fda"]
    assert fda["total"] == len(fda["records"]) == 238
    assert [len(group) for group in fda["panels"][0]["drill"]] == [50, 37, 55, 50, 46]
    latest = {r["name"]: dict(r["fields"]) for r in fda["records"] if r["year"] == "2025"}
    assert len(latest) == 46
    assert latest["Wayrilz"]["活性成分"] == "rilzabrutinib"
    assert latest["Qfitlia"]["孤儿药"] == "是"
    for r in fda["records"]:
        fields = dict(r["fields"])
        assert all(fields[k] for k in ("适应症（中文）", "疾病领域", "细分领域", "剂型（规范）", "给药途径"))
    return data


def check_year_labels(chart):
    chart.locator('svg rect').first.wait_for()
    bounds = chart.evaluate("""chart => {
        const labels = [...chart.querySelectorAll('.db-axis text')].filter(t => t.textContent.endsWith('年'));
        const bars = [...chart.querySelectorAll('svg rect')];
        return {
            years: labels.map(t => t.textContent),
            labelTop: Math.min(...labels.map(t => t.getBoundingClientRect().top)),
            barBottom: Math.max(...bars.map(b => b.getBoundingClientRect().bottom))
        };
    }""")
    assert bounds['years'] == ['2022年', '2023年', '2024年', '2025年'], bounds
    assert bounds['labelTop'] > bounds['barBottom'], bounds


def main():
    check_data()
    out = ROOT / "backend/artifacts/dashboard-check"
    out.mkdir(parents=True, exist_ok=True)
    server = ThreadingHTTPServer(("127.0.0.1", 0), partial(QuietHandler, directory=str(ASSETS)))
    temporary = tempfile.TemporaryDirectory()
    settings = Settings(_env_file=None, auth_secret='dashboard-browser-test-'+'x'*32,
                        dashboard_store_dir=Path(temporary.name), redis_cache_url='')
    store = DashboardStore(settings)
    api_app = FastAPI()
    api_app.include_router(dashboard_router(settings, store))
    server.api_client = TestClient(api_app)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        with sync_playwright() as pw:
            browser = pw.chromium.launch(channel="chrome", headless=True)
            page = browser.new_page(reduced_motion="reduce")
            errors = []
            requests = []
            page.on('request', lambda r: requests.append(r.url) if '/radar/dashboard' in r.url else None)
            page.on('pageerror', lambda e: errors.append(str(e)))
            url = f"http://127.0.0.1:{server.server_port}"
            page.goto(url + '/dashboard.html')
            page.wait_for_selector('.db-panel')
            for width in [320, 412, 1280]:
                page.set_viewport_size(dict(width=width, height=860))
                for index, count in enumerate([5, 9, 3, 10]):
                    page.locator('.db-tab').nth(index).click()
                    page.wait_for_function("() => document.querySelectorAll('.db-panel').length === " + str(count))
                    page.wait_for_timeout(180)
                    assert page.locator('.db-chart svg').count() > 0
                    assert not page.locator('details .db-legend').count()
                    if index == 0:
                        for panel, expected in [(2, 17), (3, 12)]:
                            legend = page.locator('.db-panel').nth(panel).locator('.db-legend')
                            assert legend.locator(':scope > span:visible').count() == expected
                            assert legend.evaluate('e => e.scrollWidth <= e.clientWidth + 1')
                    assert page.evaluate('document.documentElement.scrollWidth <= innerWidth + 1'), (width, index)
                    if width < 1100:
                        boxes = page.locator('.db-panel').evaluate_all('(els) => els.map(e => ({left:e.offsetLeft,top:e.offsetTop,width:e.offsetWidth}))')
                        assert len({b['left'] for b in boxes}) == 1, boxes
                        assert all(boxes[i]['top'] < boxes[i + 1]['top'] for i in range(len(boxes) - 1))
                    assert not page.locator('svg [d*="NaN"],svg [height="NaN"]').count()
                    if index == 1:
                        yoy = page.locator('.db-panel').filter(has_text='分组年度同比')
                        check_year_labels(yoy)
                        yoy.get_by_role('button', name='放大', exact=True).click()
                        check_year_labels(page.locator('.db-dialog[open]'))
                        page.keyboard.press('Escape')
                    if index in {0, 1}:
                        # A polygon with wrong winding paints almost the entire
                        # globe. Shanghai must remain a small region of the map.
                        region = page.locator('.db-svg path[aria-label^="上海"]')
                        bounds = region.evaluate('(e) => ({w:e.getBBox().width,h:e.getBBox().height})')
                        assert 0 < bounds['w'] < 35 and 0 < bounds['h'] < 35, bounds
                        if width == 412:
                            for name in ('内蒙古自治区', '黑龙江省'):
                                province = page.get_by_role('button', name=f'{name}：当前看板未收录数据', exact=True)
                                province.scroll_into_view_if_needed(timeout=3000)
                                # Use an actual point inside the irregular polygon, rather than its bounding-box center.
                                point = province.evaluate("""shape => {
                                    const box = shape.getBoundingClientRect();
                                    for (let y = box.top + 2; y < box.bottom; y += 2) {
                                        for (let x = box.left + 2; x < box.right; x += 2) {
                                            if (document.elementFromPoint(x, y) === shape) return {x, y};
                                        }
                                    }
                                    return null;
                                }""")
                                assert point, name
                                touch = page.context.new_cdp_session(page)
                                touch.send('Input.dispatchTouchEvent', {'type': 'touchStart', 'touchPoints': [point]})
                                touch.send('Input.dispatchTouchEvent', {'type': 'touchEnd', 'touchPoints': []})
                                touch.detach()
                                dialog = page.locator('.db-dialog[open]')
                                dialog.wait_for()
                                assert name in dialog.get_by_role('heading').inner_text()
                                assert '当前看板未收录该地区的数据。' in dialog.inner_text()
                                page.keyboard.press('Escape')
                                assert not page.locator('.db-dialog[open]').count()
                                assert not province.evaluate("e => e.classList.contains('is-pressed')")
                    open_table = page.locator('.db-panel').first.get_by_role('button', name='查看数据', exact=True)
                    open_table.click()
                    assert page.locator('.db-dialog[open] table').count() == 1
                    page.keyboard.press('Escape')
                    assert not page.locator('.db-dialog[open]').count()
                    assert open_table.evaluate("e => document.activeElement !== e && getComputedStyle(e).outlineStyle === 'none'")
                    page.screenshot(path=str(out / f'board-{index}-{width}.png'), full_page=True)
            # Network edges drill to the exact compounds from Excel, not inferred links.
            page.set_viewport_size(dict(width=412, height=860))
            # Let the debounced resize replace the old SVG before focusing a map region.
            page.wait_for_function("""() => {
                const svg = document.querySelector('.db-chart .db-svg');
                return svg && svg.viewBox.baseVal.width === svg.parentElement.clientWidth;
            }""")
            page.locator('.db-tab').first.click()
            active = page.locator('.db-tab.is-active')
            style = active.evaluate("e=>{const s=getComputedStyle(e);return [s.borderTopColor,s.borderBottomWidth,s.borderBottomColor]}")
            assert style == ['rgba(0, 0, 0, 0)', '3px', 'rgb(56, 211, 235)'], style
            region_mark = page.locator('.db-svg path[aria-label^="上海"]')
            page.keyboard.press('Tab')
            region_mark.focus()
            style = region_mark.evaluate("e=>{const s=getComputedStyle(e);return [s.outlineStyle,s.stroke,s.strokeWidth]}")
            assert style == ['none', 'rgb(255, 204, 117)', '2px'], style
            page.keyboard.press('Enter')
            assert page.locator('.db-dialog[open]').is_visible()
            page.keyboard.press('Escape')
            page.locator('.db-tab').nth(2).click()
            edge = page.locator('.db-edge [role=button]').first
            page.keyboard.press('Tab')
            edge.focus()
            style = edge.evaluate("e=>[getComputedStyle(e).outlineStyle,getComputedStyle(e).strokeWidth,getComputedStyle(e.previousElementSibling).stroke]")
            assert style == ['none', '18px', 'rgb(255, 204, 117)'], style
            for title in ('聚焦靶点网络', '选择靶点'):
                control = page.get_by_label(title, exact=True)
                control.click()
                sheet = page.locator('.choice-sheet[open]')
                search = sheet.get_by_label('搜索选项')
                search.fill('no-match-for-this')
                assert sheet.get_by_text('没有匹配的选项').is_visible()
                search.fill('pbps')
                sheet.locator('button[value="PBPs"]').click()
                assert not sheet.count()
            assert page.locator('.db-dialog[open]').is_visible()
            assert '6 个药品' in page.locator('.db-dialog .db-note').inner_text()
            page.locator('.db-dialog .db-record-link').first.click()
            assert page.locator('.db-fields dd').count() > 5
            page.keyboard.press('Escape')
            assert page.locator('.db-dialog .db-record-link').count() == 6
            page.keyboard.press('Escape')
            # The corrected denominator must produce 31.4%, not 733.3%.
            region = page.locator('.db-panel').nth(1)
            assert '31.4%' in region.inner_text() and '68.6%' in region.inner_text()
            # Search works and handles source text as text, never markup.
            page.get_by_role('button', name='药品明细 · 70', exact=True).click()
            page.get_by_label('搜索药品明细').fill('二甲双胍')
            assert page.locator('.db-record-link').count() > 0
            page.get_by_label('搜索药品明细').fill('<img onerror=alert(1)>')
            assert page.locator('.db-record-link').count() == 0
            page.keyboard.press('Escape')
            # Integration inside the actual app and browser/native back hook.
            assert len(requests) == 1, requests
            held = []
            page.route('**/radar/dashboard', lambda route: held.append(route), times=1)
            page.set_viewport_size(dict(width=390, height=844))
            page.goto(url + '/index.html', wait_until='domcontentloaded')
            page.locator('#launchScreen').wait_for()
            page.screenshot(path=str(out / 'launch.png'))
            assert page.locator('#launchScreen').is_visible()
            assert len(held) == 1 and len(requests) == 2
            held.pop().continue_()
            page.locator('#launchScreen').wait_for(state='hidden')
            assert not page.locator('#radarDashboard .db-loading').count()
            page.wait_for_function("async () => !!(await caches.match('/api/v1/mobile/radar/dashboard'))")
            page.wait_for_function("() => typeof switchTab === 'function'")
            page.evaluate("closeSettings()")
            page.locator('.situation-banner').first.click()
            page.locator('#radarDashboard .db-panel').first.wait_for()
            assert page.locator('#radarDashboard .db-tab .db-icon:visible').count() == 4
            assert page.locator('#radarDashboard .db-metric .db-icon:visible').count() == 4
            assert 'landscape.svg' in page.locator('#radarDashboard .db-masthead').evaluate(
                'el => getComputedStyle(el).backgroundImage')
            page.screenshot(path=str(out / 'app-landscape.png'))
            composition = page.locator('#radarDashboard .db-panel').nth(2)
            assert composition.locator('.db-legend > span:visible').count() == 17
            composition.screenshot(path=str(out / 'app-legend.png'))
            composition.get_by_role('button', name='放大', exact=True).click()
            page.locator('.db-dialog[open] .db-legend').wait_for()
            assert page.locator('.db-dialog[open] .db-legend > span:visible').count() == 17
            assert page.evaluate('bioBack()')
            # The App's touch feedback must leave SVG marks to the chart renderer.
            page.emulate_media(reduced_motion='no-preference')
            cdp = page.context.new_cdp_session(page)
            mark = page.locator('#radarDashboard .db-svg rect[role=button]').first
            mark.scroll_into_view_if_needed()
            box = mark.bounding_box()
            point = {'x':box['x']+box['width']/2, 'y':box['y']+box['height']/2}
            page.evaluate("""() => {
                window.chartTouch=[];
                document.addEventListener('pointerup', e => {
                    const shape=e.target.closest('.db-svg [role=button]');
                    if(shape) chartTouch.push({pointer:e.pointerType,stroke:getComputedStyle(shape).stroke,
                        ripple:!!document.querySelector('.touch-feedback .tap-ripple-region')});
                },true);
            }""")
            stamp = time.time()
            cdp.send('Input.dispatchTouchEvent', {'type':'touchStart','timestamp':stamp,'touchPoints':[point]})
            cdp.send('Input.dispatchTouchEvent', {'type':'touchEnd','timestamp':stamp+.05,'touchPoints':[]})
            page.locator('.db-dialog[open]').wait_for()
            assert page.evaluate('chartTouch.at(-1)') == {'pointer':'touch','stroke':'rgb(255, 204, 117)','ripple':False}
            assert not page.locator('#radarDashboard .db-svg .is-pressed').count()
            assert page.evaluate('bioBack()')
            assert not page.locator('#radarDashboard .db-svg .is-keyboard-focused').count()
            assert mark.evaluate("e => getComputedStyle(e).outlineStyle === 'none'")
            page.emulate_media(reduced_motion='reduce')
            page.get_by_role('button', name='药品明细 · 247', exact=True).click()
            assert page.evaluate('bioBack()')
            assert not page.locator('.db-dialog[open]').count()
            page.get_by_role('button', name='大屏模式', exact=True).click()
            assert page.locator('.db-expanded').count() == 1
            assert page.evaluate('bioBack()')
            assert not page.locator('.db-expanded').count()
            page.evaluate("switchTab('pulse'); switchTab('radar')")
            assert page.locator('#radarDashboard .db-panel').count() == 5
            assert len(requests) == 2, requests
            page.locator('#nav-pulse').click()
            page.locator('.situation-dot').nth(3).click()
            page.locator('.situation-banner').nth(3).click()
            assert page.locator('.db-tab').nth(3).get_attribute('aria-pressed') == 'true'
            assert page.evaluate('bioBack()')
            page.locator('.situation-dot').first.click()
            page.locator('.situation-banner').first.click()
            assert page.locator('.db-tab').first.get_attribute('aria-pressed') == 'true'
            # Concurrent remounts share the in-flight Promise, and a detached DOM
            # can remount from memory without rereading the API.
            page.evaluate("async () => { const node=document.getElementById('radarDashboard'); delete node.dataset.ready; await Promise.all([BioDashboard.mount(node),BioDashboard.mount(node)]); }")
            assert len(requests) == 2
            doc = store.inspect()
            doc['publication']['boards'][0]['title'] = '后台动态修改的主题'
            store.publish(DashboardUpdate(expected_revision=doc['revision'],publication=doc['publication']), 'browser-test')
            page.evaluate("switchTab('pulse'); switchTab('radar')")
            assert '后台动态修改' not in page.locator('.db-masthead h1').inner_text()
            assert len(requests) == 2
            page.evaluate("async () => {BioDashboard.release(); await Promise.all([BioDashboard.mount(document.getElementById('radarDashboard')),BioDashboard.mount(document.getElementById('radarDashboard'))]);}")
            assert len(requests) == 3
            assert '后台动态修改' in page.locator('.db-masthead h1').inner_text()
            # A failed request must not poison the cache: explicit retry succeeds.
            page.route('**/radar/dashboard',lambda route: route.fulfill(status=503,json={'code':503,'status':'unresolved','message':'测试暂不可用','data':{}}),times=1)
            page.evaluate("async () => {BioDashboard.release();await BioDashboard.mount(document.getElementById('radarDashboard'));}")
            page.get_by_role('button',name='重新加载',exact=True).click()
            page.locator('#radarDashboard .db-panel').first.wait_for()
            assert len(requests) == 5
            # Motion is visible only when requested and respects reduced motion.
            page.emulate_media(reduced_motion='no-preference')
            page.locator('.db-tab').nth(1).click()
            page.wait_for_function("() => document.getAnimations().some(a=>a.effect?.target?.classList.contains('db-metric'))")
            page.emulate_media(reduced_motion='reduce')
            page.locator('.db-tab').first.click()
            page.wait_for_timeout(450)
            assert not page.evaluate("document.getAnimations().some(a=>a.playState==='running' && a.effect?.target?.closest('.db-root'))")
            # Offline restart: the public snapshot includes all four boards and their drilldowns.
            page.route('**/radar/dashboard', lambda route: route.abort(), times=1)
            page.reload()
            page.locator('#launchScreen').wait_for(state='hidden')
            page.evaluate("closeSettings()")
            for board, count in [('cn1',5), ('cn2',9), ('combo',3), ('fda',10)]:
                page.evaluate("id => switchTab('radar', id)", board)
                assert page.locator('#radarDashboard .db-panel').count() == count
                assert not page.locator('#radarDashboard .db-loading').count()
            assert len(requests) == 6
            page.get_by_role('button', name='刷新', exact=True).click()
            page.wait_for_function("() => !document.querySelector('#radarDashboard .db-note button')")
            assert len(requests) == 7
            # Skipping a slow cold start still reuses the original in-flight request.
            page.evaluate("caches.delete('bioradar-public-dashboard-v1')")
            page.route('**/radar/dashboard', lambda route: held.append(route), times=1)
            page.reload(wait_until='domcontentloaded')
            page.locator('#launchSkip').click()
            page.evaluate("closeSettings();switchTab('radar','fda')")
            assert len(held) == 1 and len(requests) == 8
            held.pop().continue_()
            page.locator('#radarDashboard .db-panel').first.wait_for()
            assert page.locator('#radarDashboard .db-panel').count() == 10
            assert len(requests) == 8
            page.evaluate("refreshConnection(); closeSettings(); switchTab('radar','combo')")
            assert page.locator('#radarDashboard .db-panel').count() == 3
            assert len(requests) == 8
            assert not errors, errors
            browser.close()
            print(json.dumps(dict(status='passed', widths=[320, 412, 1280], boards=4, charts=27, errors=errors)))
    finally:
        server.shutdown()
        server.server_close()
        server.api_client.close()
        temporary.cleanup()
        thread.join(timeout=5)


if __name__ == '__main__':
    main()
