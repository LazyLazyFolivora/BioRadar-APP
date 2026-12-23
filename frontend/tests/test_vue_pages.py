"""Offline browser checks for the checked-in Vue runtime and cross-page navigation."""
import unittest
from pathlib import Path
from urllib.parse import urlsplit

from playwright.sync_api import expect, sync_playwright

WEB = Path(__file__).resolve().parents[1] / "web"


class VuePages(unittest.TestCase):
    def setUp(self):
        pw = sync_playwright().start()
        self.addCleanup(pw.stop)
        browser = pw.chromium.launch(channel="chrome")
        self.addCleanup(browser.close)
        self.page = browser.new_page(reduced_motion="reduce")
        self.page.set_default_timeout(6000)
        self.errors = []
        self.page.on("pageerror", lambda error: self.errors.append(str(error)))
        self.page.route("**/*", self.local)

    def local(self, route):
        url = urlsplit(route.request.url)
        if url.hostname != "localhost":
            return route.abort()
        if url.path.startswith("/api/"):
            return route.fulfill(status=404)
        path = (WEB / (url.path.lstrip("/") or "index.html")).resolve()
        if not path.is_relative_to(WEB) or not path.is_file():
            return route.fulfill(status=404)
        if path.suffix == ".mjs":
            return route.fulfill(path=path, content_type="text/javascript")
        route.fulfill(path=path)

    def tearDown(self):
        self.assertEqual(self.errors, [])

    def go(self, page):
        self.page.evaluate("path => location.hash = '/app/' + path", page)

    def test_demo_read_save_calendar_and_ask(self):
        page = self.page
        page.goto("http://localhost/?demo=1#/home")
        expect(page.locator("#homeDomains .domcard")).to_have_count(6)
        expect(page.locator("#homeEngines .engrow")).to_have_count(5)
        page.click(".enter-system")
        page.click("#loginBtn")
        page.locator(".pulse-card .workbench-story-link").first.click()
        page.click(".article-reading-title .bookmark")
        page.click(".article-back")
        expect(page.locator('.pulse-card .bookmark[aria-pressed=true]')).to_have_count(1)
        self.go("favorites")
        page.click(".favorite-story .bookmark")
        expect(page.locator(".favorite-empty")).to_be_visible()
        self.go("calendar")
        second = page.locator(".calendar-filters button").nth(1)
        second.click()
        expect(second).to_have_attribute("aria-pressed", "true")
        self.go("ask")
        page.locator(".asksample").first.click()
        expect(page.locator(".askans")).to_be_visible()
        page.wait_for_url("**#/app/pulse/ask")
        self.go("topics")
        follow = page.locator("[data-follow-topic]").first
        follow.click()
        expect(follow).to_have_attribute("aria-pressed", "true")

    def test_board_switch_and_about_reentry(self):
        page = self.page
        page.goto("http://localhost/?demo=1#/app/radar/class-1")
        expect(page.locator(".scene-stage")).to_be_visible()
        tabs = page.locator(".situation .page-head button")
        for index, slug in [(1, "class-2"), (2, "fda-cder"), (3, "compound"), (0, "class-1")]:
            tabs.nth(index).click()
            page.wait_for_url("**#/app/radar/" + slug)
            expect(tabs.nth(index)).to_have_attribute("aria-pressed", "true")
            expect(page.locator("#content .panel").first).to_be_visible()
        self.go("about")
        page.locator(".about-case-selector button").last.click()
        page.click(".about-case-actions button")
        expect(page.locator("#drawer")).to_be_visible()
        page.keyboard.press("Escape")
        self.go("radar/compound")
        expect(page.locator(".network")).to_be_visible()
        self.go("about")
        expect(page.locator(".about-case-selector button").first).to_have_attribute("aria-pressed", "true")
