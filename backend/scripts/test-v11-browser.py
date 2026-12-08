"""Exercise the shipped v1.1 mock through real client clicks; never calls upstream services."""

import importlib.util
import json
import os
import socket
import subprocess
import sys
import time
from pathlib import Path
from urllib.request import ProxyHandler, build_opener

from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parents[1]
MOCK = (
    ROOT.parent / "BioRadar-APP接口契约与Mock服务-v1.1(1)/BioRadar-APP接口契约与Mock服务-v1.1/mock_server.py"
)


def main():
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    proc = subprocess.Popen(
        [sys.executable, str(MOCK)],
        env={**os.environ, "MOCK_PORT": str(port)},
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    opener = build_opener(ProxyHandler({}))
    try:
        for _ in range(50):
            try:
                opener.open(f"http://127.0.0.1:{port}/health", timeout=1).close()
                break
            except OSError:
                time.sleep(0.1)
        spec = importlib.util.spec_from_file_location("contract_mock", MOCK)
        mock = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mock)
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch(channel="msedge", headless=True)
            page = browser.new_page(viewport={"width": 430, "height": 932}, reduced_motion="reduce")
            errors = []
            page.on("pageerror", lambda error: errors.append(str(error)))
            page.goto("http://127.0.0.1:18765/app/")
            page.evaluate(
                """async port => {
                openSettings(); $('apiAddress').value='http://127.0.0.1:' + port;
                $('username').value='mock-reader'; $('password').value='mock-only';
                await connectApi({preventDefault(){}});
            }""",
                port,
            )
            expect(page.locator("#pulseSignalList .content-article").first).to_be_visible()
            page.locator("#pulseSignalList").get_by_role("button", name="通知", exact=False).click()
            expect(page.locator("#contentBody .document-notification").first).to_be_visible()
            assert "422" not in page.locator("#contentBody").inner_text()
            page.get_by_role("button", name="全部标为已读", exact=True).click()
            expect(page.locator("#contentBody .document-notification").first).to_be_visible()
            seen = set()
            docs = [(d, False) for d in mock.ARTICLES.values()] + [
                (d, True) for d in mock.REPORT_DOCS.values()
            ]
            for doc, report in docs:
                page.evaluate(
                    "async arg=>openGeneratedArticle(arg.id,arg.report)",
                    {"id": doc["doc_id"], "report": report},
                )
                expect(page.locator("#contentBody .reader-article")).to_be_visible()
                for block in doc["blocks"]:
                    seen.add(block["type"])
                    expect(page.locator('[id="block-' + block["block_id"] + '"]')).to_have_count(1)
                if report and doc.get("toc"):
                    page.locator(".article-toc button").last.click()
                    expect(
                        page.locator('[id="block-' + doc["toc"][-1]["block_id"] + '"]')
                    ).to_be_in_viewport()
                if doc.get("corrections"):
                    expect(page.locator(".document-change").first).to_be_visible()
            assert seen == {
                "heading",
                "paragraph",
                "bullet_list",
                "stat_row",
                "figure",
                "table",
                "callout",
                "coverage_note",
                "judgment_box",
                "expert_commentary",
                "lead_notice",
            }, seen
            page.get_by_role("button", name="有帮助", exact=True).click()
            expect(page.get_by_role("button", name="有帮助", exact=True)).to_have_attribute(
                "aria-pressed", "true"
            )
            with page.expect_download() as pending:
                page.get_by_role("button", name="导出 DOCX", exact=True).click()
            download = pending.value
            download.save_as(ROOT / "artifacts/v11-browser-export.docx")
            tagged = next(d for d in mock.ARTICLES.values() if d.get("entity_tags"))
            await_tag = tagged["entity_tags"][0]
            page.evaluate("id => openGeneratedArticle(id)", tagged["doc_id"])
            page.locator("#contentBody .entity-tag").first.click()
            expect(page.locator("#contentBody h2")).to_have_text(await_tag["label"])
            expect(page.locator("#contentBody .content-article").first).to_be_visible()
            page.get_by_role("button", name="科研", exact=True).click()
            expect(page.get_by_role("button", name="科研", exact=True)).to_have_attribute(
                "aria-pressed", "true"
            )
            page.evaluate("() => openTagPage('modality:adc')")
            expect(page.locator("#contentBody")).to_contain_text("暂无概况")
            page.evaluate("() => openTagPage('unknown:future id/with slash')")
            expect(page.locator("#contentBody")).to_contain_text("暂无可见内容")
            page.evaluate("() => closeContentPanel()")
            page.get_by_role("button", name="药学与质量", exact=True).first.click()
            page.wait_for_function(
                "state.pulseCategory === 'pharm' && !document.querySelector('#pulseSignalList').textContent.includes('加载内容')"
            )
            page.evaluate(
                "id => openGeneratedArticle(id)",
                next(
                    d["doc_id"]
                    for d in mock.ARTICLES.values()
                    if any(b["type"] == "expert_commentary" for b in d["blocks"])
                ),
            )
            expect(page.locator(".expert-commentary").first).to_contain_text("观点摘录，未核实")
            page.screenshot(path=str(ROOT / "artifacts/v12-commentary.png"), full_page=True)
            # Future block types do not break rendering and text is never interpreted as HTML.
            rendered = page.evaluate("""() => {
              const blocks=renderDocumentBlocks({blocks:[{type:'future'},{type:'paragraph',block_id:'safe',nature:'fact',text:'<img src=x onerror=alert(1)>'}],citations:[]});
              return {count:blocks.length, images:blocks[0].querySelectorAll('img').length};
            }""")
            assert rendered == {"count": 1, "images": 0}
            assert not errors, errors
            page.screenshot(path=str(ROOT / "artifacts/v11-browser.png"))
            result = {
                "passed": True,
                "documents": len(docs),
                "block_types": sorted(seen),
                "notifications": True,
                "feedback": True,
                "docx_download": True,
                "entity_tags_and_columns": True,
                "summary_unavailable": True,
                "js_errors": errors,
            }
            (ROOT / "artifacts/v11-browser.json").write_text(
                json.dumps(result, ensure_ascii=False, indent=2), "utf-8"
            )
            print(json.dumps(result, ensure_ascii=False))
            browser.close()
    finally:
        proc.terminate()
        proc.wait(timeout=10)


if __name__ == "__main__":
    main()
