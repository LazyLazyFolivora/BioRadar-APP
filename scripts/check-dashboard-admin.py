"""Browser checks for dashboard editing and delayed-response draft safety."""
import json
import sys
import tempfile
import threading
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'backend'))
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient
from playwright.sync_api import sync_playwright
from radar_backend.admin import AdminAuth
from radar_backend.api import create_app
from radar_backend.config import Settings
from radar_backend.dashboard import DashboardStore


class Handler(SimpleHTTPRequestHandler):
    def log_message(self, *_args):
        pass

    def api(self):
        length = int(self.headers.get('Content-Length', '0'))
        response = self.server.client.request(self.command, self.path,
            content=self.rfile.read(length) if length else None,
            headers={k:v for k,v in self.headers.items() if k.lower() in {'authorization','content-type'}})
        self.send_response(response.status_code)
        for key in ('Content-Type','Content-Security-Policy','X-Content-Type-Options','Cache-Control'):
            if key in response.headers:
                self.send_header(key,response.headers[key])
        self.end_headers()
        self.wfile.write(response.content)

    def do_GET(self):
        if self.path.startswith(('/api/','/admin')):
            self.api()
        else:
            super().do_GET()

    do_PUT = api
    do_POST = api


def main():
    with tempfile.TemporaryDirectory() as directory:
        settings=Settings(_env_file=None,auth_secret='admin-dashboard-browser-'+'x'*32,
                          dashboard_store_dir=Path(directory),redis_cache_url='')
        store=DashboardStore(settings)
        def authenticate(_self, value):
            if not value or not value.startswith('Bearer '):
                raise HTTPException(401)
            return SimpleNamespace(id='operator-test',username='editor')
        with patch.object(AdminAuth,'authenticate',authenticate):
            app=create_app(settings,database=SimpleNamespace())
            server=ThreadingHTTPServer(('127.0.0.1',0),partial(Handler,directory=str(ROOT/'backend')))
            server.client=TestClient(app)
            thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start()
            try:
                with sync_playwright() as pw:
                    browser=pw.chromium.launch(channel='chrome',headless=True)
                    page=browser.new_page(viewport={'width':1440,'height':960})
                    errors=[];page.on('pageerror',lambda e:errors.append(str(e)))
                    page.add_init_script("sessionStorage.setItem('radar-admin-token','operator-test')")
                    page.route('**/api/v1/admin/jobs?*',lambda route:route.fulfill(json={'data':{'items':[],'total':0}}))
                    page.goto(f'http://127.0.0.1:{server.server_port}/admin/#dashboard')
                    title=page.get_by_label('主题标题',exact=True)
                    title.wait_for()
                    title.fill('管理员修改的创新药看板')
                    # Live public payload is unchanged until publication.
                    assert store.inspect()['publication']['boards'][0]['title'] != title.input_value()
                    page.get_by_role('button',name='发布修改',exact=True).click()
                    page.get_by_text('与已保存版本一致',exact=False).wait_for()
                    assert store.inspect()['publication']['boards'][0]['title'] == '管理员修改的创新药看板'
                    first=page.locator('.dashboard-panel-editor').first
                    first.locator('summary').first.click()
                    values=first.get_by_label('图表类型',exact=True).locator('option').evaluate_all('(els)=>els.map(e=>e.value)')
                    assert 'bar' not in values and 'donut' not in values
                    page.get_by_label('搜索看板药品').fill('不可能存在的药品名称')
                    assert '共 0 条' in page.locator('.dashboard-editor').inner_text()
                    page.get_by_label('搜索看板药品').fill('')
                    # A publish response arriving after page navigation must unlock
                    # the new editor, and never permit edits during that publish.
                    held=[]
                    page.route('**/api/v1/admin/dashboard',lambda route:held.append(route) if route.request.method=='PUT' else route.continue_())
                    title.fill('延迟发布后返回')
                    page.get_by_role('button',name='发布修改',exact=True).click()
                    page.wait_for_timeout(80)
                    assert held
                    page.get_by_role('link',name='生成任务',exact=False).click()
                    page.get_by_role('link',name='态势看板',exact=False).click()
                    title.wait_for()
                    assert title.is_disabled()
                    held.pop().continue_()
                    page.wait_for_function("() => !document.querySelector('[aria-label=主题标题]').disabled")
                    assert title.input_value() == '延迟发布后返回'
                    # Old-session publication cannot overwrite the new session's draft.
                    title.fill('旧会话待返回')
                    page.get_by_role('button',name='发布修改',exact=True).click()
                    page.wait_for_timeout(80)
                    assert held
                    page.evaluate("signOut();token='new-session';enter('new-editor')")
                    title.wait_for();title.fill('新会话草稿不能覆盖')
                    held.pop().continue_()
                    page.wait_for_timeout(250)
                    assert title.input_value() == '新会话草稿不能覆盖'
                    # Reload must not discard edits typed while its response is delayed.
                    page.unroute('**/api/v1/admin/dashboard')
                    delayed=[]
                    page.route('**/api/v1/admin/dashboard',lambda route:delayed.append(route))
                    page.on('dialog',lambda dialog:dialog.accept())
                    page.get_by_role('button',name='重新加载',exact=True).click()
                    page.wait_for_timeout(80)
                    title.fill('加载期间继续编辑')
                    delayed.pop().continue_()
                    page.wait_for_timeout(250)
                    assert title.input_value() == '加载期间继续编辑'
                    out=ROOT/'backend/artifacts/dashboard-check';out.mkdir(parents=True,exist_ok=True)
                    page.screenshot(path=str(out/'admin-editor.png'),full_page=True)
                    assert not errors,errors
                    browser.close()
                    print(json.dumps({'status':'passed','admin_edit_publish':True,'late_response_safety':True,'errors':errors}))
            finally:
                server.shutdown();server.server_close();server.client.close();thread.join(timeout=5)


if __name__=='__main__':
    main()
