"""Run against the built PC client with Playwright. No mailbox credentials needed."""
import os
from playwright.sync_api import sync_playwright, expect

ROOT = os.getenv("IMAIL_TEST_ORIGIN", "http://127.0.0.1:3000")
ROW = dict(uid="1", seen=True, subject="Test", attachments=[], date="", snippet="",
           **{"from": "test@example.org"})
PNG = "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII="
HTML = f"""
<h2>Verify your sign-in</h2><p>Extra verification</p><div>012345</div>
<p>Expires soon</p><p><strong>Device:</strong> Browser</p>
<b>Above</b><img src="data:image/png;base64,{PNG}" alt="Example"><i>Below</i>
<img src="https://tracker.invalid/a" srcset="https://tracker.invalid/b 2x">
<div style="background-image:url(https://tracker.invalid/c)">End</div>
<p>Invoice</p><div>123456</div>
"""


def run(browser):
    page = browser.new_page(permissions=["clipboard-read", "clipboard-write"], service_workers="block")
    page.add_init_script("""localStorage.setItem('ithute-webmail-trusted-image-senders','["example.org"]')""")
    external, requests = [], []

    def route(r):
        url = r.request.url
        if "tracker.invalid" in url:
            external.append(url)
            return r.abort()
        if "/api/" not in url:
            return r.continue_() if url.startswith(ROOT + "/") else r.abort()
        key = url.split("/webmail/")[-1].split("?")[0]
        if key == "messages/1/content":
            requests.append(url)
            return r.fulfill(json=dict(has_html=True, body_html=HTML, remote_images_blocked=1))
        return r.fulfill(json={
            "session": dict(address="qa@example.org", authenticated=True),
            "messages": dict(items=[ROW], total=1),
            "messages/1": dict(**ROW, body_html="<p>Preview</p>"),
            "folders": dict(items=[dict(name="INBOX")]),
        }.get(key, dict(items=[])))

    page.route("**/*", route)
    page.goto(ROOT + "/webmail?message=1", wait_until="domcontentloaded")
    reader = page.locator("[data-imail-rich-root]:visible")
    copy = reader.get_by_role("button", name="Copy code")
    expect(copy).to_have_count(1)
    copy.click()
    expect(reader.get_by_role("button", name="Copied")).to_be_visible()
    assert page.evaluate("navigator.clipboard.readText()") == "012345"
    expect(reader.locator("b")).to_have_text("Above")
    expect(reader.locator("i")).to_have_text("Below")
    expect(reader.locator("img")).to_have_count(1)
    assert reader.locator("img").evaluate("img => img.naturalWidth") == 1
    assert requests and all("show_images=false" in url for url in requests)
    assert not external
    page.close()


if __name__ == "__main__":
    with sync_playwright() as p:
        chromium = p.chromium.launch(args=["--disable-dev-shm-usage"])
        run(chromium)
        chromium.close()
