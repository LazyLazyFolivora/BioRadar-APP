"""Exercise the real admin release page and API with an isolated publication folder."""
import json
import sys
import tempfile
import threading
from functools import partial
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT/'backend'), str(ROOT/'backend/tests')]
from fastapi import HTTPException
from fastapi.testclient import TestClient
from playwright.sync_api import sync_playwright
from radar_backend.admin import AdminAuth
from radar_backend.api import create_app
from radar_backend.app_updates import AppReleaseStore
from radar_backend.config import Settings
from test_app_updates import apk_bytes


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *_args):
        pass

    def forward(self):
        size=int(self.headers.get('content-length','0'))
        response=self.server.client.request(self.command,self.path,
            content=self.rfile.read(size) if size else None,
            headers={k:v for k,v in self.headers.items() if k.lower() in {'authorization','content-type'}})
        self.send_response(response.status_code)
        for key in ('Content-Type','Content-Security-Policy','X-Content-Type-Options','Cache-Control'):
            if key in response.headers:self.send_header(key,response.headers[key])
        self.end_headers();self.wfile.write(response.content)

    do_GET=forward
    do_POST=forward
    do_PUT=forward


def main():
    with tempfile.TemporaryDirectory() as directory:
        settings=Settings(_env_file=None,auth_secret='browser-updates-test-'+'x'*32,app_updates_dir=Path(directory),redis_cache_url='')
        store=AppReleaseStore(settings)
        apk=Path(directory)/'test.apk';apk.write_bytes(apk_bytes())
        next_apk=Path(directory)/'next.apk';next_apk.write_bytes(apk_bytes(code=24,name='1.8.1'))
        def authenticate(_self, value):
            if value!='Bearer release-test':raise HTTPException(401)
            return SimpleNamespace(id='test-operator',username='editor')
        with patch.object(AdminAuth,'authenticate',authenticate):
            app=create_app(settings,database=SimpleNamespace())
            server=ThreadingHTTPServer(('127.0.0.1',0),Handler)
            server.client=TestClient(app)
            thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start()
            try:
                with sync_playwright() as pw:
                    browser=pw.chromium.launch(channel='chrome',headless=True)
                    page=browser.new_page(viewport={'width':1280,'height':1000})
                    errors=[];page.on('pageerror',lambda e:errors.append(str(e)))
                    page.add_init_script("sessionStorage.setItem('radar-admin-token','release-test')")
                    page.goto(f'http://127.0.0.1:{server.server_port}/admin/#appupdates')
                    for width,height in [(1366,650),(1280,720),(900,450),(390,844)]:
                        page.set_viewport_size({'width':width,'height':height})
                        page.reload()
                        page.get_by_label('选择 APK').wait_for()
                        link=page.locator('.sidebar [data-page="appupdates"]')
                        bounds=link.bounding_box()
                        assert bounds['y']>=0 and bounds['y']+bounds['height']<=height, bounds
                        assert bounds['x']>=0 and bounds['x']+bounds['width']<=width, bounds
                        if width>700:
                            assert page.locator('.sidebar nav').evaluate("n=>getComputedStyle(n).overflowY")=='auto'
                            footer=page.locator('.sidebar-bottom').bounding_box()
                            assert footer['y']+footer['height']<=height, footer
                            # Bottom entries must be reachable by scrolling independently of the page.
                            page.locator('.sidebar nav').evaluate('n=>n.scrollTop=n.scrollHeight')
                            audit=page.locator('[data-page="audit"]').bounding_box()
                            assert audit['y']+audit['height']<=footer['y'], audit
                        link.click()
                        assert page.locator('#page-title').inner_text()=='安卓版本'
                        assert page.get_by_role('button',name='上传 APK',exact=True).is_visible()
                    page.set_viewport_size({'width':1280,'height':1000})
                    page.get_by_label('选择 APK').set_input_files(str(apk))
                    page.route('**/api/v1/admin/app-updates/apks',
                        lambda route: route.fulfill(status=413,content_type='text/html',
                            body='<html><body><h1>413 Request Entity Too Large</h1></body></html>'))
                    page.get_by_role('button',name='上传 APK',exact=True).click()
                    page.get_by_text('安装包超过网关上传限制（HTTP 413）',exact=False).wait_for()
                    page.unroute('**/api/v1/admin/app-updates/apks')
                    page.get_by_role('button',name='上传 APK',exact=True).click()
                    page.get_by_text('上传完成，尚未发布。',exact=False).wait_for()
                    assert page.get_by_label('versionCode',exact=True).input_value()=='23'
                    assert page.get_by_label('版本名称',exact=True).input_value()=='1.8.0'
                    assert store.current()['release'] is None
                    page.get_by_label('更新说明',exact=True).fill('优化态势看板，支持应用内更新。')
                    page.get_by_role('button',name='保存发布',exact=True).click()
                    page.get_by_text('已发布：1.8.0（23）',exact=True).wait_for()
                    assert store.current()['release']['notes']=='优化态势看板，支持应用内更新。'
                    page.reload()
                    page.get_by_text('当前已启用：1.8.0（23）',exact=True).wait_for()
                    notes=page.get_by_label('更新说明',exact=True)
                    assert notes.input_value()=='优化态势看板，支持应用内更新。'
                    page.get_by_label('选择 APK').set_input_files(str(next_apk))
                    page.get_by_role('button',name='上传 APK',exact=True).click()
                    page.get_by_text('上传完成，尚未发布。',exact=False).wait_for()
                    assert notes.input_value()==''
                    assert store.current()['release']['version_code']==23
                    notes.fill('优化内容提交流程。\n修复已知问题。')
                    page.get_by_role('button',name='保存发布',exact=True).click()
                    page.get_by_text('已发布：1.8.1（24）',exact=True).wait_for()
                    update=server.client.get('/api/v1/mobile/app/update?version_code=23').json()['data']
                    assert update['update_available'] and update['latest']['notes']=='优化内容提交流程。\n修复已知问题。'
                    page.get_by_label('启用更新提示',exact=True).uncheck()
                    page.get_by_role('button',name='保存发布',exact=True).click()
                    page.get_by_text('已停用更新提示：1.8.1（24）',exact=True).wait_for()
                    assert not store.current()['enabled']
                    screenshot=ROOT/'backend/artifacts/update-e2e/admin.png';screenshot.parent.mkdir(parents=True,exist_ok=True)
                    page.screenshot(path=str(screenshot),full_page=True)
                    assert not errors,errors
                    browser.close()
                    print(json.dumps({'status':'passed','upload_publish_disable':True,'errors':errors}))
            finally:
                server.shutdown();server.server_close();server.client.close();thread.join(timeout=5)


if __name__=='__main__':
    main()
