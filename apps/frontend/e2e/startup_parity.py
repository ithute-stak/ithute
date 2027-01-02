"""Exercise the shared pre-login UI with synthetic responses and no live services."""
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

APPS = Path(__file__).resolve().parents[2]
DESKTOP = APPS / "frontend/fast-start.js"
MOBILE = APPS / "imail_mobile/web/fast-start.js"
ORIGIN = "https://mail.example.test"


def check(browser, mobile, external, signed_in):
    path = "/webmail/mobile/" if mobile else "/webmail"
    if external:
        path += "?external=1"
    api = "/api/v1/webmail/" + ("external/" if external else "")
    page = browser.new_page(viewport={"width": 390 if mobile else 1366, "height": 800})
    requests = []

    def respond(route):
        if route.request.url == ORIGIN + path:
            shell = '<div id="startup"></div>' if mobile else ""
            return route.fulfill(content_type="text/html", body=shell + '<div id="imail-fast"></div>')
        requests.append((route.request.method, route.request.url))
        if not signed_in:
            return route.fulfill(status=401, json={})
        return route.fulfill(json={
            "address": "qa@example.test",
            "items": [{"from": "QA", "subject": "<b>Invoice</b>", "seen": False}],
        })

    page.route("**/*", respond)
    page.goto(ORIGIN + path)
    page.add_script_tag(path=str(MOBILE if mobile else DESKTOP))
    if signed_in:
        title = page.locator("summary.unread strong")
        expect(title).to_have_text("<b>Invoice</b>")
        expect(title.locator("b")).to_have_count(0)
    else:
        expect(page.locator("input[type=email]")).to_be_visible()
        expect(page.locator("input[type=password]")).to_be_visible()
    assert requests == [("GET", ORIGIN + api + "messages?folder=INBOX&limit=5&offset=0")], requests
    page.close()


if __name__ == "__main__":
    assert DESKTOP.read_bytes() == MOBILE.read_bytes(), "Startup bundles diverged"
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch()
        for mobile, external in ((False, False), (True, False), (True, True)):
            for signed_in in (False, True):
                check(browser, mobile, external, signed_in)
        browser.close()
    print("All six iMail startup scenarios passed")
