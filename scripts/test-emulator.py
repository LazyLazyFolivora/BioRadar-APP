"""Run BioRadar's installed Android WebView and verify both data paths."""
import argparse
import contextlib
import json
import subprocess
import time
from http.server import ThreadingHTTPServer
from pathlib import Path
from runpy import run_path
from threading import Thread
from urllib.request import urlopen

from websockets.sync.client import connect

ROOT = Path(__file__).resolve().parents[1]
APP = "cn.bioradar.mobile"


@contextlib.contextmanager
def serve_mock():
    mock = run_path(str(ROOT / "BioRadar-APP接口契约与Mock服务-v1.1(1)/BioRadar-APP接口契约与Mock服务-v1.1/mock_server.py"))
    with ThreadingHTTPServer(("127.0.0.1", 0), mock["MockHandler"]) as server:
        Thread(target=server.serve_forever, daemon=True).start()
        try:
            yield server.server_port
        finally:
            server.shutdown()


class WebView:
    def __init__(self, socket):
        self.socket = socket
        self.sequence = 0

    def call(self, method, **params):
        self.sequence += 1
        self.socket.send(json.dumps({"id": self.sequence, "method": method, "params": params}))
        while True:
            result = json.loads(self.socket.recv(timeout=12))
            if result.get("id") != self.sequence:
                continue
            if "error" in result:
                raise RuntimeError(result["error"])
            return result.get("result", {})

    def js(self, expression):
        value = self.call("Runtime.evaluate", expression=expression, returnByValue=True, awaitPromise=True)
        if "exceptionDetails" in value:
            raise RuntimeError(value["exceptionDetails"])
        return value["result"].get("value")

    def wait(self, expression):
        deadline = time.monotonic() + 12
        while time.monotonic() < deadline:
            if self.js(expression):
                return
            time.sleep(0.2)
        raise AssertionError(expression)

    def text(self, selector, expected):
        self.wait(f"document.querySelector({json.dumps(selector)})?.textContent.includes({json.dumps(expected)})")

    def tap(self, selector, text=None):
        selector = json.dumps(selector)
        target = f"document.querySelector({selector})" if text is None else (
            f"Array.from(document.querySelectorAll({selector})).find(element => element.textContent.includes({json.dumps(text)}))"
        )
        self.wait(f"Boolean({target})")
        self.js(f"""(() => {{
            const item = {target};
            item.scrollIntoView({{block:'nearest', inline:'nearest'}});
            item.click();
        }})()""")

    def fill(self, selector, value):
        self.js(f"""(() => {{
            const item=document.querySelector({json.dumps(selector)});
            item.value={json.dumps(value)};
            item.dispatchEvent(new Event('input', {{bubbles:true}}));
        }})()""")


def inspect_pages(ui, device, screenshot, port):
    ui.wait("document.querySelectorAll('#pulseSignalList .signal-row').length === 5")
    screenshot("01-pulse")
    size = device("shell", "wm", "size").decode().strip().splitlines()[-1].rsplit(" ", 1)[-1]
    width, height = (int(value) for value in size.split("x"))
    ratio = ui.js("window.devicePixelRatio")
    point = ui.js("""(() => {
        const rect = document.querySelector('#scopeTriggerBtn').getBoundingClientRect();
        return [rect.x + rect.width / 2, rect.y + rect.height / 2, innerHeight];
    })()""")
    status_inset = (height - round(point[2] * ratio)) - round(24 * ratio)
    x = min(width - 1, round(point[0] * ratio))
    y = round(point[1] * ratio) + status_inset
    badge_y = ui.js("""(() => {
        const rect = document.querySelector('.mobile-banner').getBoundingClientRect();
        return rect.y + rect.height / 2;
    })()""")
    ui.js("""(() => {
        const feedback = document.querySelector('.touch-feedback');
        const observer = new MutationObserver(() => {
            const ripple = feedback.lastElementChild;
            if (!ripple) return;
            const animation = ripple.getAnimations()[0];
            if (!animation) return;
            animation.pause();
            animation.currentTime = 120;
            observer.disconnect();
        });
        observer.observe(feedback, {childList: true});
    })()""")
    device("shell", "input", "tap", str(width // 2), str(round(badge_y * ratio) + status_inset))
    ui.wait("document.querySelector('.tap-ripple')?.getAnimations()[0]?.playState === 'paused'")
    ui.js("new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve)))")
    screenshot("05-touch-ripple")
    ui.js("document.querySelector('.touch-feedback').replaceChildren()")
    ui.js("""(() => {
        window.observedBoundedTap = false;
        const feedback = document.querySelector('.touch-feedback');
        new MutationObserver(records => {
            if (records.some(record => Array.from(record.addedNodes).some(region =>
                region.classList?.contains('tap-ripple-region')
                && getComputedStyle(region).overflow === 'hidden'))) window.observedBoundedTap = true;
        }).observe(feedback, {childList: true});
    })()""")
    device("shell", "input", "tap", str(x), str(y))
    ui.wait("window.observedBoundedTap")
    ui.wait("document.querySelector('#scopeBackdrop').classList.contains('open')")
    ui.tap("#spacePills button", "长三角对标")
    ui.tap("#scopeBackdrop button", "应用视域")
    ui.text("#pulseSignalList", "内置样例仅覆盖")
    ui.tap("#scopeTriggerBtn")
    ui.tap("#scopeBackdrop button", "重置默认")
    ui.tap("#scopeBackdrop button", "应用视域")
    ui.wait("document.querySelectorAll('#pulseSignalList .signal-row').length === 5")
    ui.tap(".search-pill")
    ui.fill("#searchInput", "尼莫地平")
    ui.js("submitSearch()")
    ui.tap("#searchResults .result-button", "尼莫地平")
    ui.tap(".layer-tab", "L3 产品")
    ui.text("#objPageBody", "生产企业")
    device("shell", "input", "keyevent", "4")
    ui.wait("!document.querySelector('#objectOverlay').classList.contains('open')")
    ui.js("closeSearch()")
    ui.tap("#nav-ask")
    ui.fill("#aiInput", "查询尼莫地平持有人")
    ui.tap(".ai-send-btn")
    ui.text("#chatFeed", "确定事实")
    ui.text("#chatFeed", "可能相关")
    screenshot("02-ask")
    ui.tap("#chatFeed .cite-btn")
    ui.text("#provSheetContent", "vid_nimodipine_l3")
    screenshot("03-provenance")
    device("shell", "input", "keyevent", "4")
    ui.wait("!document.querySelector('#provBackdrop').classList.contains('open')")
    ui.tap("#chatFeed button", "把此问题转为活专题")
    ui.tap("#compileButton")
    ui.text("#mcpPreviewText", "未执行实时检索")
    ui.fill("#topicName", "安卓验收专题")
    ui.tap("#createTopicButton")
    ui.text("#reportList", "配方已保存在本机")
    ui.tap("#nav-pulse")
    ui.text("#homeQuickTopics", "安卓验收专题")
    ui.tap("#nav-radar")
    ui.text("#radarDetails", "前沿赛道季度态势")
    ui.tap("#nav-calendar")
    ui.wait("document.querySelectorAll('#calList .cal-card').length === 4")
    ui.tap("button[aria-label='下个月']")
    ui.wait("document.querySelectorAll('#calList .cal-card').length === 1")
    ui.text("#calList", "中药保护")
    screenshot("04-calendar")
    ui.tap(".mobile-banner button")
    ui.fill("#apiAddress", f"http://127.0.0.1:{port}")
    ui.fill("#username", "demo")
    ui.fill("#password", "demo")
    ui.tap("#connectButton")
    ui.text("#environmentBadge", "网关连接")
    ui.wait("document.querySelectorAll('#pulseSignalList .signal-row').length === 5")
    ui.js("openProvenance('missing-version')")
    ui.text("#provSheetContent", "该版本的原件暂不可用")
    ui.js("closeProvenance(); openProvenance('vid_innovent_p19')")
    ui.wait("document.querySelector('#provSheetContent img')?.naturalWidth > 0")
    ui.js("closeProvenance()")
    ui.tap("#nav-topics")
    ui.tap(".mcp-cta-btn")
    ui.tap("#compileButton")
    ui.text("#mcpPreviewText", "匹配动态")
    ui.fill("#topicName", "安卓接口验收")
    ui.tap("#createTopicButton")
    ui.text("#reportList", "安卓接口验收")
    ui.tap("#nav-ask")
    ui.fill("#aiInput", "查询尼莫地平持有人")
    ui.tap(".ai-send-btn")
    ui.text("#chatFeed", "确定事实")
    ui.tap("#chatFeed .cite-btn")
    ui.text("#provSheetContent", "vid_nimodipine_l3")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--device", required=True)
    parser.add_argument("--adb", default="adb")
    parser.add_argument("--screenshots", type=Path)
    args = parser.parse_args()
    if not args.device.startswith("emulator-"):
        parser.error("Use a designated emulator. The suite resets the test application's WebView data.")

    def device(*arguments):
        return subprocess.check_output([args.adb, "-s", args.device, *arguments], timeout=25)

    def screenshot(name):
        if args.screenshots:
            args.screenshots.mkdir(parents=True, exist_ok=True)
            (args.screenshots / f"{name}.png").write_bytes(device("exec-out", "screencap", "-p"))

    with serve_mock() as port:
        remote = f"tcp:{port}"
        device("reverse", remote, remote)
        local = None
        try:
            device("shell", "am", "start", "-W", "-n", APP + "/.MainActivity")
            pid = device("shell", "pidof", APP).decode().strip().split()[0]
            forward = device("forward", "tcp:0", "localabstract:webview_devtools_remote_" + pid).decode().strip()
            local = "tcp:" + forward
            for _ in range(25):
                try:
                    with urlopen(f"http://127.0.0.1:{forward}/json/list", timeout=2) as response:
                        targets = json.load(response)
                        if targets:
                            break
                except OSError:
                    pass
                time.sleep(1)
            else:
                raise RuntimeError("Android WebView did not expose a debugging target.")
            target = next(item for item in targets if item["url"].endswith("/index.html"))
            with connect(target["webSocketDebuggerUrl"], open_timeout=5) as socket:
                webview = WebView(socket)
                webview.js("localStorage.clear(); setTimeout(() => location.reload(), 0); true")
                time.sleep(1)
                inspect_pages(webview, device, screenshot, port)
        finally:
            if local:
                device("forward", "--remove", local)
            device("reverse", "--remove", remote)
    print("Android emulator passed the offline and native HTTP Mock journeys.")


if __name__ == "__main__":
    main()
