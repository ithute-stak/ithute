"""Validate the built nginx image, encrypted storage and a fresh offline navigation."""
from urllib.parse import urlsplit

from playwright.sync_api import sync_playwright

BASE = "http://127.0.0.1:18080/webmail/mobile/"
READER = BASE + "offline/index.html"
SECRET = "test only passphrase 312"


def unlock(page, password):
    page.fill("#pass", password)
    page.click("#go")


def verify_editor(browser, width):
    page = browser.new_page(viewport={"width": width, "height": 600})
    page.route("**/flutter_bootstrap.js", lambda route: route.abort())
    page.goto(BASE)
    page.evaluate("""() => {
        const e = document.createElement('imail-editor');
        e.style.cssText = 'width:100%;height:520px';
        document.body.replaceChildren(e);
        e.setBody('', '');
    }""")
    editor = page.locator('imail-editor')
    field = page.get_by_role('textbox', name='Message body')
    field.click()
    page.keyboard.type('Hello Ithute')
    page.keyboard.press('Control+a')
    page.get_by_title('Bold', exact=True).click()
    page.get_by_title('Font family').select_option('Georgia')
    page.get_by_title('Color', exact=True).click()
    page.get_by_title('Text #087044').click()
    plain, html = editor.evaluate('e => [e.plain, e.rich]')
    assert plain == 'Hello Ithute' and 'georgia' in html.lower(), html
    assert 'bold' in html or '<b>' in html, html
    assert 'color:' in html, html
    page.get_by_title('Preview', exact=True).click()
    assert field.get_attribute('contenteditable') == 'false'
    assert editor.evaluate('e => e.scrollWidth <= e.clientWidth')
    editor.evaluate('(e, args) => e.setBody(...args)', [plain, html])
    assert field.inner_text() == plain
    page.get_by_title('Insert', exact=True).click()
    editor.evaluate("e => e.setBody('BeforeAfter', '')")
    field.click()
    page.keyboard.press('Home')
    for _ in range(6):
        page.keyboard.press('ArrowRight')
    png = page.evaluate("""() => {
        const c = document.createElement('canvas');
        c.width = 670; c.height = 120;
        c.getContext('2d').fillRect(0,0,670,120);
        return c.toDataURL().split(',')[1];
    }""")
    import base64
    with page.expect_file_chooser() as chooser:
        page.get_by_title("Insert picture", exact=True).click()
    chooser.value.set_files({"name": "example.png", "mimeType": "image/png", "buffer": base64.b64decode(png)})
    field.locator("img").wait_for()
    plain, html = editor.evaluate('e => [e.plain, e.rich]')
    assert plain == 'Before[Picture]After', plain
    assert html.index('Before') < html.index('data:image/png') < html.index('After')
    editor.evaluate('(e, args) => e.setBody(...args)', [plain, html])
    page.get_by_title('Preview', exact=True).click()
    assert field.locator("img").evaluate("img => img.width <= img.parentElement.clientWidth")
    assert field.evaluate('e => e.scrollWidth <= e.clientWidth')
    page.close()


def verify_preview(browser):
    page = browser.new_page(service_workers="block")
    page.route("**/flutter_bootstrap.js", lambda r: r.abort(), times=1)
    page.route("**/api/**", lambda r: r.fulfill(json={
        "address": "test@example.invalid",
        "items": [{"subject": "<img src=x>", "snippet": "preview only"}]
    }))
    page.goto(BASE, wait_until="commit")
    page.locator("summary").click()
    assert page.get_by_text("preview only").is_visible()
    assert page.locator("summary img").count() == 0
    page.locator("#startup").wait_for(state="detached", timeout=30000)
    page.close()


def verify_external_login(browser, width):
    page = browser.new_page(service_workers="block", viewport={"width": width, "height": 800})
    address = "test@example.invalid"
    calls = []

    def mock_mail(route):
        path = urlsplit(route.request.url).path.removeprefix("/api/v1/webmail/")
        calls.append(path)
        if path == "messages":
            return route.fulfill(status=401, json={})
        if path in ("external/auto-session", "external/session"):
            return route.fulfill(json={"authenticated": True, "address": address})
        if path == "external/folders":
            return route.fulfill(json={"items": [{"name": "INBOX"}]})
        if path == "external/messages":
            return route.fulfill(json={"items": [], "total": 0})
        return route.fulfill(json={"items": []})

    page.route("**/api/**", mock_mail)
    # Keep the quick form available until the login navigates. Then boot the real app.
    page.route("**/flutter_bootstrap.js", lambda r: r.fulfill(
        content_type="application/javascript", body=""), times=1)
    page.goto(BASE)
    page.locator("input[type=email]").fill(address)
    page.locator("input[type=password]").fill("mock-only")
    with page.expect_response(lambda r: urlsplit(r.url).path == "/api/v1/webmail/external/folders"):
        page.get_by_role("button", name="Sign in", exact=True).click()
    page.locator("#startup").wait_for(state="detached", timeout=30000)
    assert page.url.split("#")[0] == BASE + "?external=1", page.url
    assert calls[:2] == ["messages", "external/auto-session"], calls
    assert all(path.startswith("external/") for path in calls[1:]), calls
    assert "external/session" in calls and calls.count("external/messages") >= 2, calls
    page.close()


def verify_startup(browser):
    page = browser.new_page(service_workers="block")
    page.route("**/api/**", lambda r: r.fulfill(status=401, json={}))
    page.route("**/flutter_bootstrap.js", lambda r: r.abort(), times=2)
    page.goto(BASE, wait_until="domcontentloaded")
    page.locator("#retry").wait_for(state="visible")
    assert page.locator("#startup").is_visible()
    assert page.locator("#desktop a").get_attribute("href") == "/webmail"
    with page.expect_navigation(wait_until="domcontentloaded"):
        page.locator("#retry").click()
    page.locator("flutter-view").wait_for(state="attached", timeout=30000)
    page.locator("#startup").wait_for(state="detached", timeout=30000)
    page.close()
    print("Startup recovery passed")


with sync_playwright() as playwright:
    browser = playwright.chromium.launch(channel="chrome")
    verify_preview(browser)
    verify_startup(browser)
    for width in (360, 1240):
        verify_external_login(browser, width)
        verify_editor(browser, width)
    context = browser.new_context()
    context.set_default_timeout(10000)
    source = context.new_page()
    source.route("**/flutter_bootstrap.js", lambda route: route.abort())
    source.goto(BASE)
    source.evaluate("""
        window.ch = new BroadcastChannel('imail-save-' + 'a'.repeat(32));
        ch.onmessage = () => ch.postMessage(JSON.stringify({
            subject: 'Invoice443', from: 'Sender', date: 'Today',
            text: '<b>PrivateMessage</b>'
        }));
    """)
    page = context.new_page()
    page.on("pageerror", lambda error: print("page error", error))
    page.goto(READER + "#" + "a" * 32)
    page.wait_for_selector("#go:enabled")
    page.fill("#confirm", SECRET)
    unlock(page, SECRET)
    page.wait_for_selector("details")
    raw = page.evaluate("JSON.stringify(localStorage)")
    assert all(value not in raw for value in ["PrivateMessage", "Invoice443", SECRET, "Sender"])
    print("Encrypted storage passed")
    # Background alerts must not replace the offline reader's worker.
    scopes = source.evaluate("""async () => {
        const alert = await navigator.serviceWorker.register('./alerts/sw.js');
        const reader = await navigator.serviceWorker.getRegistration('./offline/index.html');
        return [alert.scope, reader.scope];
    }""")
    assert scopes == [BASE + "alerts/", BASE + "offline/"]
    print("Separate alert and offline worker scopes passed")
    source.close()
    page.close()

    context.set_offline(True)
    page = context.new_page()
    page.on("dialog", lambda dialog: dialog.accept())
    page.goto(READER)
    page.wait_for_selector("#pass")
    unlock(page, "wrong passphrase")
    page.wait_for_selector("#error:not(:empty)")
    assert page.locator("article").count() == 0
    unlock(page, SECRET)
    page.wait_for_selector("details")
    page.click("summary")
    assert page.inner_text("article") == "<b>PrivateMessage</b>"
    assert page.locator("article b").count() == 0
    print("Offline reopen, wrong passphrase and literal HTML passed")
    page.fill("#search", "nomatch")
    assert not page.locator("details").count()
    page.fill("#search", "invoice")
    page.click("summary")
    page.click("details button")
    page.wait_for_selector("details", state="detached")
    page.click("#lock")
    unlock(page, SECRET)
    page.wait_for_selector("#opened")
    assert not page.locator("details").count()
    page.click("#clear")
    page.wait_for_selector("#clear", state="hidden")
    assert page.evaluate("localStorage.getItem('imail.encrypted.v1')") is None
    print("Search, removal and erase passed")
    browser.close()
