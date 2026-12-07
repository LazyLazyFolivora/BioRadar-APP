"""Read generated content through the Android native network bridge."""

import json
import subprocess
import time
from pathlib import Path
from runpy import run_path
from urllib.request import urlopen

from websockets.sync.client import connect

ROOT = Path(__file__).resolve().parents[1]
APP = "cn.bioradar.mobile"
ADB = "E:/SDKs/platform-tools/adb.exe"
DEVICE = "emulator-5556"
WebView = run_path(str(ROOT.parent / "scripts/test-emulator.py"))["WebView"]


def device(*args):
    return subprocess.check_output([ADB, "-s", DEVICE, *args], timeout=25)


def main():
    password = next(
        line.removeprefix("密码 ")
        for line in (ROOT / ".local-access.txt").read_text("utf-8").splitlines()
        if line.startswith("密码 ")
    )
    device("reverse", "tcp:18765", "tcp:18765")
    device("shell", "am", "start", "-W", "-n", APP + "/.MainActivity")
    pid = device("shell", "pidof", APP).decode().strip().split()[0]
    port = device("forward", "tcp:0", "localabstract:webview_devtools_remote_" + pid).decode().strip()
    try:
        for _ in range(30):
            try:
                with urlopen(f"http://127.0.0.1:{port}/json/list", timeout=2) as response:
                    pages = json.load(response)
                if pages:
                    break
            except OSError:
                pass
            time.sleep(0.2)
        page = next(p for p in pages if p["url"].endswith("/index.html"))
        with connect(page["webSocketDebuggerUrl"], open_timeout=5) as socket:
            ui = WebView(socket)
            ui.js("setTimeout(() => location.reload(), 0); true")
            time.sleep(0.5)
            ui.wait("typeof openSettings === 'function' && typeof openGeneratedArticle === 'function'")
            ui.js("openSettings()")
            ui.fill("#apiAddress", "http://127.0.0.1:18765")
            ui.fill("#username", "demo")
            ui.fill("#password", password)
            ui.tap("#connectButton")
            ui.wait("mobileApi.contentBackend")
            ui.wait("document.querySelectorAll('#pulseSignalList .content-title').length > 0")
            ui.tap("#pulseSignalList .content-title")
            ui.text("#contentBody", "引用与出处")
            ui.tap("#contentBody details summary")
            ui.text("#contentBody", "demo-regulatory")
            (ROOT / "artifacts/android-live-article.png").write_bytes(device("exec-out", "screencap", "-p"))
            device("shell", "input", "keyevent", "4")
            ui.wait("!document.querySelector('#contentOverlay').classList.contains('open')")
            ui.tap("#pulseSignalList button", "我的快讯")
            ui.wait("document.querySelectorAll('#pulseSignalList .content-title').length > 0")
            ui.tap("#pulseSignalList button", "任务记录")
            ui.text("#contentBody", "快讯生成")
            ui.js("closeContentPanel()")
            ui.tap("#nav-topics")
            ui.wait("document.querySelectorAll('#reportList .report-card').length > 0")
            ui.tap("#reportList button", "阅读专题简报")
            ui.text("#contentBody", "引用与出处")
            (ROOT / "artifacts/android-live-topic.png").write_bytes(device("exec-out", "screencap", "-p"))
            ui.js("closeContentPanel(); switchTab('pulse')")
    finally:
        device("forward", "--remove", "tcp:" + port)
        # Keep reverse forwarding so the user can inspect this development backend.
    print("Android native backend journeys passed: platform, private history, jobs, report, citations, back.")


if __name__ == "__main__":
    main()
