"""Offline browser regressions. Run with Python Playwright and Chrome installed."""

import unittest
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlsplit

from playwright.sync_api import expect, sync_playwright

WEB = Path(__file__).resolve().parents[1] / "web"


class ReportReaderTests(unittest.TestCase):
    def setUp(self):
        pw = sync_playwright().start()
        self.addCleanup(pw.stop)
        browser = pw.chromium.launch(channel="chrome")
        self.addCleanup(browser.close)
        self.days = ["2026-12-18", "2026-12-20"]
        self.unavailable = set()
        self.capabilities = {}
        self.journals = []
        self.requests = []
        self.errors = []
        self.page = browser.new_page()
        self.page.set_default_timeout(5000)
        self.page.on("pageerror", lambda error: self.errors.append(str(error)))
        self.page.route("**/*", self.respond)
        self.page.goto("https://portal.test/#/app/daily")

    def tearDown(self):
        self.assertEqual(self.errors, [])

    def respond(self, route):
        url = urlsplit(route.request.url)
        self.requests.append(url.path)
        if url.hostname != "portal.test":
            return route.abort()
        if not url.path.startswith("/api/v1/mobile/"):
            file = (WEB / (url.path.lstrip("/") or "index.html")).resolve()
            if not file.is_relative_to(WEB) or not file.is_file():
                return route.fulfill(status=404)
            if file.suffix == ".mjs":
                return route.fulfill(path=file, content_type="text/javascript")
            return route.fulfill(path=file)
        path = unquote(url.path.removeprefix("/api/v1/mobile/"))
        if path == "auth/login":
            user = route.request.post_data_json["username"]
            data = {"user": {"user_id": user}, "token": "fixture", "expires_in": 3600}
            data["capabilities"] = self.capabilities
        elif path == "daily/journals":
            data = {"issues": self.journals}
        elif path == "daily/journals/dec/pdf":
            return route.fulfill(content_type="application/pdf", body=b"%PDF-1.4\n%%EOF")
        elif path == "daily/issues":
            data = {"issues": [{"date": day} for day in self.days]}
        elif path == "feed":
            data = {"items": [{"id": "1", "title": "监管动态", "card_kind": "fact", "column_code": "regulatory"},
                              {"id": "2", "title": "企业动态", "result_nature": "lead", "column_code": "industry"}]}
        elif path.startswith("daily/issues/"):
            day = path.split("/")[-1]
            if day in self.unavailable:
                return route.fulfill(status=503, json={"detail": "测试暂不可用"})
            card = {"id": "event", "title": day, "domain": "clinical",
                    "references": [{"id": "source-" + day, "source": day}]}
            data = {"issue": {"date": day, "sections": [{"title": "临床", "cards": [card]}]}}
        elif path == "objects/search" and parse_qs(url.query).get("q") == ["ADC"]:
            data = {"items": [{"name": "ADC", "tag_id": "drug:ADC"}]}
        elif path == "tags/drug:ADC/feed":
            data = {"tag": {"label": "ADC"}, "items": []}
        elif path == "tags/drug:ADC/summary":
            data = {"blocks": [{"text": "测试概况"}]}
        else:
            data = {}
        route.fulfill(json={"status": "normal", "data": data})

    def login(self, user):
        self.page.fill("#inAccount", user)
        self.page.fill("#inPassword", "fixture")
        self.page.click("#loginBtn")
        self.page.wait_for_url("**#/app/**")

    def test_account_change_refreshes_index_and_isolates_favorites(self):
        page = self.page
        self.login("reader-a")
        page.click(".report-passage .bookmark")
        page.click("#gateway")
        page.click("#account-exit")
        self.days.append("2026-12-21")
        self.login("reader-b")
        expect(page.locator(".report-cover-date")).to_contain_text("2026.12.21")
        page.click('a[href="#/app/favorites"]:visible')
        expect(page.locator(".favorite-empty")).to_be_visible()
        page.reload()
        expect(page.locator(".favorite-empty")).to_be_visible()
        page.click("#gateway")
        page.click("#account-exit")
        self.login("reader-a")
        page.click('a[href="#/app/favorites"]:visible')
        expect(page.locator(".favorite-story__body")).to_contain_text("2026-12-20")

    def test_beijing_midnight_updates_current_week(self):
        self.page.clock.install(time="2026-12-20T15:59:20Z")
        self.login("reader")
        dates = self.page.locator(".report-cover-date")
        expect(dates).to_contain_text("2026.12.14")
        self.days.append("2026-12-21")
        self.page.clock.fast_forward(61_000)
        expect(dates).to_contain_text("2026.12.21")

    def test_partial_retry_and_saved_sources(self):
        page = self.page
        self.unavailable.add(self.days[-1])
        self.login("reader")
        expect(page.locator(".report-passage h3")).to_have_text(self.days[0])
        self.unavailable.clear()
        page.click("#daily .callout .btn")
        expect(page.locator(".report-passage h3")).to_have_text(self.days[-1])
        page.click(".report-passage .bookmark")
        page.click('a[href="#/app/favorites"]:visible')
        page.click(".favorite-story__body button")
        expect(page.locator("#drawer .evidence-links button")).to_have_count(2)

    def test_public_urls_cannot_enter_offline_examples(self):
        page = self.page
        page.goto("https://portal.test/?demo=1#/app/about")
        expect(page.locator("#inAccount")).to_be_visible()
        expect(page.locator("#inAccount")).to_have_value("")
        self.login("reader")
        page.wait_for_url("**#/app/pulse")
        expect(page.locator('[data-view="about"]')).to_have_count(0)
        expect(page.locator(".portal-links")).to_be_hidden()
        expect(page.locator(".account-app")).to_be_hidden()
        page.evaluate("location.hash = '#/app/pulse/ask'")
        page.wait_for_url("**#/app/pulse")
        self.assertFalse(set(self.requests) & {"/daily-fixture.mjs", "/about-flow.mjs", "/mobile-fixtures.json"})

    def test_feed_filters_skip_unconnected_scope_and_keep_working_options(self):
        self.capabilities = {"generated_content": True, "async_jobs": True, "is_demo": True}
        self.login("reader")
        page = self.page
        page.click('a[href="#/app/pulse"]:visible')
        page.click(".pulse-filter__more summary")
        filters = page.locator(".pulse-more__filters")
        expect(filters).not_to_contain_text("视域")
        expect(filters).not_to_contain_text("监管预警")
        expect(page.locator(".news-categories")).to_contain_text("监管")
        expect(page.locator(".pulse-toolbar")).not_to_contain_text("定制资讯")
        filters.get_by_text("线索", exact=True).click()
        expect(page.locator(".pulse-list")).to_contain_text("企业动态")
        expect(page.locator(".pulse-list")).not_to_contain_text("监管动态")
        self.assertNotIn("/api/v1/mobile/scope/options", self.requests)

    def test_unavailable_topics_and_empty_catalog_on_mobile(self):
        page = self.page
        page.set_viewport_size({"width": 390, "height": 844})
        page.goto("https://portal.test/?period=journal&journal=old#/app/daily")
        self.login("reader")
        expect(page.locator(".report-cover-date")).to_be_visible()
        expect(page.locator(".report-mode")).to_have_text(["周报", "月报"])
        self.assertNotIn("journal", page.url)
        page.evaluate("location.hash = '#/app/topics/research/123'")
        page.wait_for_url("**#/app/topics")
        expect(page.get_by_text("全部专题", exact=True).first).to_be_visible()
        expect(page.locator(".mcpcta")).to_have_count(0)
        self.assertNotIn("/api/v1/mobile/custom-topics/jobs/123", self.requests)

    def test_enabled_services_and_published_journal_remain_accessible(self):
        self.capabilities = {"generated_content": True, "async_jobs": True,
                             "resumable_ask": True, "hosted_topics": True}
        self.journals = [{"id": "dec", "month": "2026-12", "title": "十二月刊"}]
        page = self.page
        self.login("reader")
        page.get_by_text("智库月报", exact=True).click()
        expect(page.locator(".report-journal-actions [download]")).to_have_attribute("download", "dec.pdf")
        self.assertEqual(self.requests.count("/api/v1/mobile/daily/journals"), 1)
        page.click(".portal-links a")
        expect(page.locator(".askbar textarea")).to_be_visible()
        expect(page.locator(".ask-switch")).to_have_count(0)
        page.click('a[href="#/app/topics"]:visible')
        expect(page.locator(".mcpcta")).to_have_count(2)

    def test_live_search_opens_entity(self):
        self.login("reader")
        self.page.click("#object-search")
        self.page.fill(".qfind input", "ADC")
        self.page.click(".qfind .btn")
        self.page.click(".qfindhit")
        expect(self.page.locator("#drawerBody")).to_contain_text("测试概况")


if __name__ == "__main__":
    unittest.main()
