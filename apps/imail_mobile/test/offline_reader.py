"""Validate the built nginx image, encrypted storage and a fresh offline navigation."""
from playwright.sync_api import sync_playwright

BASE = "http://127.0.0.1:18080/webmail/mobile/"
READER = BASE + "offline/index.html"
SECRET = "test only passphrase 312"


def unlock(page, password):
    page.fill("#pass", password)
    page.click("#go")


with sync_playwright() as playwright:
    browser = playwright.chromium.launch(channel="chrome")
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
