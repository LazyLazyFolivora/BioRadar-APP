"""Browser regression for curation, publication, and session isolation; no live data."""
import json
import base64
import threading
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]


class QuietHandler(SimpleHTTPRequestHandler):
    def log_message(self, *_args):
        pass


def main():
    server = ThreadingHTTPServer(("127.0.0.1", 0), partial(QuietHandler, directory=str(ROOT / "backend")))
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    state = {"curated": None, "published": False, "archived": False, "rules":[], "user_status":"pending"}
    item = {"id":"source-test","title":"ADC 监管进展","kind":"brief","summary":"已生成的研究摘要",
            "body":"需要管理员审阅的原稿正文。", "revision":1,"moderation_revision":1,"published_at":"2026-12-10"}

    def reply(route):
        path = urlparse(route.request.url).path.removeprefix('/api/v1/admin')
        if path == '/auth/me':
            data = {"username":"test-editor"}
        elif path == '/publication-rules':
            if route.request.method=='POST':
                rule=route.request.post_data_json
                state['rules']=[{**rule,'revision':1,'user_name':'测试用户','updated_by':'test-editor'}]
                data=state['rules'][0]
            else: data={"items":state['rules'],"total":len(state['rules'])}
        elif path == '/user-contents':
            data={"items":[{**item,'user_id':'user-A','user_name':'测试用户','status':state['user_status'],'source_status':'published'}],"total":1}
        elif path == '/user-contents/source-test':
            data={**item,'user_id':'user-A','status':state['user_status'],'source_status':'published','review_revision':1,
                  'media':[{'sha256':'a'*64,'caption':'原始研究配图','attribution':'原始来源署名'}]}
        elif path == '/user-contents/source-test/review':
            state['review']=route.request.post_data_json;state['user_status']='published'
            data={'status':'approved','public_id':'public-test'}
        elif path.startswith('/media/'):
            assert route.request.headers.get('authorization')=='Bearer test-session'
            route.fulfill(status=200,content_type='image/png',body=base64.b64decode('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+j4MsAAAAASUVORK5CYII='))
            return
        elif path == '/library/candidates':
            data = {"items":[item],"total":1}
        elif path == '/library/candidates/source-test':
            data = item
        elif path == '/library/candidates/source-test/curate':
            state['curated'] = route.request.post_data_json
            data = {"content_id":"public-test","topic_id":"theme-test","status":"draft"}
        elif path == '/library':
            data = {"items": [] if state['archived'] or 'topic_report' in route.request.url else [{
                "topic_id":"theme-test","title":"公共监管主题","prompt":"关注监管变化","kind":"brief",
                "available_content_count":int(state['published'])}],"next_offset":None}
        elif path == '/contents/public-test':
            data = {**item,"id":"public-test","status":"published" if state['published'] else "draft",
                    "sections":[],"citations":[],"coverage":{},"requested_at":"2026-12-10"}
        elif path == '/contents/public-test/moderation':
            state['published'] = True
            data = {"status":"published"}
        elif path == '/library/theme-test/archive':
            state['archived'] = True
            data = {"status":"archived"}
        else:
            raise AssertionError('Unexpected request: ' + path)
        route.fulfill(status=200, content_type='application/json', body=json.dumps({"data":data}))

    try:
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch(channel='chrome', headless=True)
            context = browser.new_context(viewport={"width":1280,"height":900})
            context.add_init_script("sessionStorage.setItem('radar-admin-token','test-session')")
            page = context.new_page()
            errors = []
            page.on('pageerror', lambda error: errors.append(str(error)))
            page.route('**/api/v1/admin/**', reply)
            page.goto(f'http://127.0.0.1:{server.server_port}/admin/index.html#library')
            page.get_by_role('button', name='预览并收录', exact=True).click()
            page.get_by_role('heading', name='预览并收录为公共内容', exact=True).wait_for()
            page.locator('select[name=target]').select_option('theme-test')
            assert page.locator('textarea[name=prompt]').is_disabled()
            page.get_by_role('button', name='收录为待审核内容', exact=True).click()
            page.get_by_role('button', name='审核并发布', exact=True).click()
            page.get_by_role('button', name='发布内容', exact=True).click()
            page.wait_for_function("!document.querySelector('#modal').open")
            assert state['curated']['target_topic_id'] == 'theme-test'
            assert state['curated']['expected_revision'] == 1
            assert state['published']
            output = ROOT/'backend/artifacts/admin-library.png'
            page.screenshot(path=str(output))
            page.get_by_role('button', name='停止推荐', exact=True).click()
            page.wait_for_function("!document.querySelector('#page-content').innerText.includes('1 篇已发布')")
            assert state['archived']
            page.get_by_role('link',name='用户内容',exact=False).click()
            page.get_by_role('button',name='设置发布规则',exact=True).click()
            assert page.locator('select[name=enabled]').input_value()=='false'
            page.locator('select[name=enabled]').select_option('true')
            page.get_by_role('button',name='保存发布规则',exact=True).click()
            page.wait_for_function("() => !document.querySelector('#modal').open")
            assert state['rules'][0]['user_id']=='user-A' and state['rules'][0]['enabled']
            page.get_by_role('button',name='预览与审核',exact=True).click()
            page.get_by_text('原始来源署名',exact=True).wait_for()
            page.wait_for_function("() => document.querySelector('.source-gallery img')?.naturalWidth > 0")
            page.get_by_role('button',name='审核并公开',exact=True).click()
            page.get_by_role('button',name='通过并公开',exact=True).click()
            page.wait_for_function("() => !document.querySelector('#modal').open")
            assert state['review']['expected_review_revision']==1
            assert state['user_status']=='published'
            page.get_by_role('link',name='发布白名单',exact=False).click()
            page.get_by_role('button',name='修改',exact=True).wait_for()
            page.screenshot(path=str(ROOT/'backend/artifacts/admin-publication-rules.png'))
            # A response arriving after sign-out must not reopen the private preview.
            page.evaluate("""async()=>{
              const original=api;
              api=async path=>path.startsWith('/library?') ? new Promise(resolve=>{window.finishLibrary=resolve}) : original(path);
              window.pendingPreview=curateDialog('source-test');
            }""")
            page.wait_for_function("typeof finishLibrary==='function'")
            page.evaluate("""async()=>{signOut();finishLibrary({items:[]});await pendingPreview;}""")
            assert not page.locator('#modal').is_visible()
            assert page.locator('#login-view').is_visible()
            assert not errors, errors
            print(json.dumps({"curation":"passed","publication":"passed","session_isolation":"passed"}))
            browser.close()
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)


if __name__ == '__main__':
    main()
