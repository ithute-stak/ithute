"""First-click navigation regression for actual Ithute control-centre links.

Run against the local Next.js server started by auth-browser-e2e.yml.
API responses are mocked so navigation is not conflated with backend latency.
"""
import json
import time
from itertools import count
from urllib.parse import urlparse

from playwright.sync_api import sync_playwright

BASE_URL = "http://127.0.0.1:3000"
CLICK_TRACE_SEQUENCE = count()


def mock_api(route):
    path = urlparse(route.request.url).path
    payload = {"items": [], "total": 0}
    if path == "/api/v1/auth/me":
        payload = {"email": "owner@ithute.co.ls", "full_name": "Ithute Owner", "is_platform_owner": True, "mfa_enabled": True}
    elif path in ("/api/v1/tenants", "/api/v1/me/memberships", "/api/v1/audit/platform"):
        payload = []
    elif path == "/api/v1/me/customer-application":
        payload = {"application": None}
    elif path == "/api/v1/auth/capabilities":
        payload = {"local_auth_enabled": True, "central_auth_enabled": False}
    route.fulfill(status=200, content_type="application/json", body=json.dumps(payload))


def verify_direct_navigation(page, target, expected_path):
    """Record the first actual click before waiting for a route transition."""
    link = page.locator("aside:visible").get_by_role("link", name=target, exact=True)
    assert link.get_attribute("href") == expected_path, (
        f"{target}: href differs from expected {expected_path}"
    )
    # The document-level capture handler runs before React's delegated click
    # handlers. It establishes whether the browser delivered the first click.
    click_events = []
    callback = "recordIthuteNavigationClick" + str(next(CLICK_TRACE_SEQUENCE))
    page.expose_function(callback, lambda event: click_events.append(event))
    page.evaluate("""(callback) => {
      document.addEventListener("click", event => {
        const link = event.target.closest?.('a[href]');
        if (link) window[callback]({
          href: link.getAttribute("href"),
          trusted: event.isTrusted,
          time: performance.now()
        });
      }, {capture: true, once: true});
    }""", callback)
    started = time.monotonic()
    link.click()
    try:
        page.wait_for_url(f"{BASE_URL}{expected_path}", timeout=15000)
    except Exception as error:
        raise AssertionError(
            f"First-click navigation failed: {target} -> {expected_path}; "
            f"observed_url={page.url}; clicks={click_events}; "
            f"elapsed_ms={int((time.monotonic() - started) * 1000)}"
        ) from error
    assert click_events and click_events[0]["href"] == expected_path, (
        f"{target}: route changed without expected initial click evidence: {click_events}"
    )
    print(json.dumps({
        "event": "first_click_navigation",
        "label": target,
        "destination": expected_path,
        "elapsed_ms": int((time.monotonic() - started) * 1000),
        "clicks": click_events,
    }))


def main():
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch()
        for viewport in ({"width": 1440, "height": 900}, {"width": 390, "height": 844}):
            context = browser.new_context(viewport=viewport, service_workers="block")
            page = context.new_page()
            page.route("**/api/v1/**", mock_api)
            page.route("**/health/ready", lambda route: route.fulfill(status=200, body="ok"))
            page.goto(f"{BASE_URL}/dashboard")
            page.locator(".control-shell-topbar").wait_for(state="visible", timeout=15000)

            mobile = viewport["width"] < 1024
            if mobile:
                page.get_by_role("button", name="Toggle navigation").click()
            # Expanders are distinct from direct links: one click expands a category.
            page.locator("aside:visible").get_by_role("button", name="Mail platform").click()
            verify_direct_navigation(page, "Mailboxes", "/mailboxes")
            if mobile:
                page.get_by_role("button", name="Toggle navigation").click()
            verify_direct_navigation(page, "Command centre", "/dashboard")
            # Each direct route should navigate after exactly one click, not a retry.
            for group, label, destination in (
                ("Domains & DNS", "Domain portfolio", "/domains"),
                ("Domains & DNS", "DNS zones", "/dns"),
                ("Application hosting", "Hosted projects", "/hosting"),
                ("Business", "Billing & subscription", "/billing"),
            ):
                page.goto(f"{BASE_URL}/dashboard")
                page.locator(".control-shell-topbar").wait_for(state="visible", timeout=15000)
                if mobile:
                    page.get_by_role("button", name="Toggle navigation").click()
                sidebar = page.locator("aside:visible")
                sidebar.get_by_role("button", name=group).click()
                assert sidebar.get_by_role("link", name=label, exact=True).is_visible()
                verify_direct_navigation(page, label, destination)
            # Check the signed-out webmail route at both viewport sizes.
            page.route("**/api/v1/**", lambda route: route.fulfill(status=401, json={}))
            page.goto(f"{BASE_URL}/webmail")
            banner = page.locator(".imail-login-shell .imail-partner-banner:visible").first
            banner.wait_for(state="visible")
            box = banner.bounding_box()
            assert box and box["width"] > 180 and box["x"] >= -1, box
            assert box["x"] + box["width"] <= viewport["width"] + 1, box
            assert abs(box["width"] / box["height"] - 2048 / 682) < 0.02, box
            assert banner.evaluate("""async el => {
              const src = getComputedStyle(el).backgroundImage.split('"')[1];
              const image = new Image();
              image.src = src;
              await image.decode();
              return image.naturalWidth === 2048 && image.naturalHeight === 682;
            }""")
            action = page.locator(".imail-login-primary:visible").first
            assert action.evaluate("el => getComputedStyle(el).backgroundColor") == "rgb(11, 78, 49)"
            assert action.evaluate("el => getComputedStyle(el).color") == "rgb(255, 255, 255)"
            shadow = action.evaluate("el => getComputedStyle(el).boxShadow")
            assert "rgb(205, 171, 80)" in shadow, shadow
            print("iMail theme verified", viewport)
            print("iMail banner verified", viewport, box)
            account = {"address": "test@example.invalid", "theme": None}

            unseen = {"INBOX": 7, "Sent": 0, "Archive": 123}
            held = []
            delay_path = None
            sidebar_values = []
            logouts = []

            def totals():
                return [{"name": name, "messages": 300 + (max(0, value - 7) if name == "INBOX" else 0),
                         "unseen": value} for name, value in unseen.items()]

            def mailbox(route):
                path = urlparse(route.request.url).path
                payload = {"items": []}
                if path.endswith("/appearance/sidebar"):
                    if route.request.method == "PUT":
                        change = route.request.post_data_json
                        assert change["address"] == account["address"]
                        sidebar_values.append(change["collapsed"])
                    payload = {"address": account["address"], "collapsed": sidebar_values[-1] if sidebar_values else None}
                elif path.endswith("/appearance"):
                    if route.request.method == "PUT":
                        change = route.request.post_data_json
                        assert change["address"] == account["address"]
                        if not change["initialize"] or account["theme"] is None:
                            account["theme"] = change["theme"]
                    payload = account
                elif path.endswith("/session"):
                    if route.request.method == "DELETE":
                        logouts.append(list(sidebar_values))
                    payload = {"address": "test@example.invalid", "authenticated": True}
                elif path.endswith("/folders"):
                    payload = {"items": [{"name": name} for name in ("Sent", "INBOX", "Archive")]}
                elif path.endswith("/folder-counts"):
                    payload = {"address": account["address"], "items": totals()}
                elif path.endswith("/messages"):
                    payload = {"total": 300, "items": [{
                        "uid": "1", "from": "Sender <sender@example.invalid>",
                        "subject": "Unread example", "seen": unseen["INBOX"] == 6, "snippet": "Preview",
                        "date": "2026-01-01T08:00:00Z", "attachments": [],
                    }]}
                    if unseen["INBOX"] in (8, 9, 10):
                        payload["items"].insert(0, {**payload["items"][0],
                            "uid": str(unseen["INBOX"]), "subject": f"Live letter {unseen['INBOX']}"})
                        payload["total"] = 300 + unseen["INBOX"] - 7
                    if "live=true" in route.request.url and delay_path != "/folder-counts":
                        payload.update(address=account["address"], counts=totals())
                if delay_path and path.endswith(delay_path):
                    held.append((route, payload))
                    return
                route.fulfill(status=200, json=payload)

            page.add_init_script("""window.EventSource = class extends EventTarget {
                constructor(url) {
                    super();
                    if (url.split('?')[0].endsWith('/webmail/events/stream')) window.mailStream = this;
                }
                close() { if (window.mailStream === this) window.mailStream = null; }
            };""")
            page.route("**/api/v1/**", mailbox)
            for theme, background in (("light", "rgb(229, 246, 237)"), ("dark", "rgb(25, 59, 43)")):
                account["theme"] = theme
                page.evaluate("""theme => localStorage.setItem(
                    'ithute-imail-preferences-v4', JSON.stringify({theme}))""", theme)
                page.reload()
                row = page.locator('[data-imail-unread="true"]:visible').first
                row.wait_for(state="visible")
                dot = row.locator(".imail-unread-dot")
                assert dot.is_visible()
                assert dot.evaluate("el => getComputedStyle(el).backgroundColor") == "rgb(205, 171, 80)"
                actual = row.evaluate("el => getComputedStyle(el).backgroundColor")
                assert actual == background, (theme, actual)
                print("Unread colours verified", viewport, theme)
            appearance = page.get_by_role("combobox", name="Appearance")
            appearance.wait_for(state="visible")
            assert appearance.evaluate("""el => {
                const r = el.getBoundingClientRect();
                return r.left >= 0 && r.right <= innerWidth &&
                    document.elementFromPoint(r.x + r.width / 2, r.y + r.height / 2) === el;
            }""")
            with page.expect_response(lambda r: r.url.endswith("/appearance") and r.request.method == "PUT"):
                appearance.select_option("system")
            assert account["theme"] == "system"
            live_rows = page.locator('[data-imail-unread="true"]:visible')
            if mobile:
                unseen.update(INBOX=8)
                page.evaluate("window.mailStream.dispatchEvent(new Event('mailbox.changed'))")
                live_rows.filter(has_text="Live letter 8").first.wait_for(timeout=4000)
                assert live_rows.filter(has_text="Live letter 8").count() == 1
                page.get_by_role("button", name="Open folders", exact=True).click()
            folders = page.get_by_role("navigation", name="Mailbox folders")
            folders.get_by_role("button", name="INBOX").first.wait_for()
            assert "INBOX" in folders.locator("button").first.inner_text()
            if not mobile:
                page.get_by_role("button", name="Collapse sidebar").click()
                assert not folders.is_visible()
                rail = page.get_by_role("navigation", name="Compact mailbox navigation")
                rail.wait_for()
                assert 44 <= rail.bounding_box()["width"] <= 80
                inbox = rail.get_by_role("button", name="INBOX", exact=True)
                archive = rail.get_by_role("button", name="Archive", exact=True)
                inbox.locator('[data-imail-unread-count="7"]').wait_for()
                assert inbox.inner_text().strip() == "7"
                assert archive.inner_text().strip() == "99+"
                assert archive.get_attribute("title") == "Archive, 123 unread"
                assert rail.get_by_role("button", name="Sent", exact=True).locator("[data-imail-unread-count]").count() == 0
                # Hold the combined response, then exercise the legacy fallback
                # with the separate totals delayed. Neither may partially commit.
                example = live_rows.filter(has_text="Unread example")
                for delay_path, old, new in [("/messages", 7, 6), ("/folder-counts", 6, 7)]:
                    unseen.update(INBOX=new)
                    page.evaluate("window.mailStream.dispatchEvent(new Event('flags_changed'))")
                    deadline = time.monotonic() + 5
                    while not held and time.monotonic() < deadline:
                        page.wait_for_timeout(25)
                    assert held
                    if delay_path == "/messages":
                        assert held[0][1]["counts"] == totals()
                    page.evaluate("() => new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve)))")
                    assert held and inbox.inner_text().strip() == str(old)
                    assert example.count() == int(old == 7)
                    delay_path = None
                    while held:
                        pending, response_body = held.pop()
                        pending.fulfill(status=200, json=response_body)
                    inbox.locator(f'[data-imail-unread-count="{new}"]').wait_for(timeout=4000)
                    assert example.count() == int(new == 7)
                print("Read and unread stayed paired with the mailbox count for combined and fallback responses")
                unseen.update(INBOX=8)
                page.evaluate("window.mailStream.dispatchEvent(new Event('inbox.changed'))")
                page.get_by_text("New mail in Inbox", exact=True).wait_for(timeout=2000)
                inbox.locator('[data-imail-unread-count="8"]').wait_for(timeout=4000)
                page.get_by_text("Live letter 8", exact=True).first.wait_for(timeout=4000)
                unseen.update(INBOX=9)
                page.evaluate("window.mailStream.dispatchEvent(new Event('ready'))")
                inbox.locator('[data-imail-unread-count="9"]').wait_for(timeout=4000)
                page.get_by_text("Live letter 9", exact=True).first.wait_for(timeout=4000)
                unseen.update(INBOX=10)
                page.evaluate("window.dispatchEvent(new Event('online'))")
                page.get_by_text("Live letter 10", exact=True).first.wait_for(timeout=4000)
                assert live_rows.filter(has_text="Live letter 10").count() == 1
                print("Arrival, stream recovery and online updated the inbox without refresh")
                unseen.update(INBOX=11)
                page.evaluate("""snapshot => window.mailStream.dispatchEvent(
                    new MessageEvent('inbox.page', {data:JSON.stringify(snapshot)}))""", {
                    "address": account["address"], "folder": "INBOX", "total": 304,
                    "counts": totals(), "items": [{"uid": str(304-i), "subject": f"Stream row {i}",
                        "seen": i >= 11, "from": "test@example.invalid", "attachments": [],
                        "date": "2026-01-01T08:00:00Z", "snippet": "Preview"} for i in range(50)]})
                inbox.locator('[data-imail-unread-count="11"]').wait_for(timeout=2000)
                page.get_by_text("Stream row 0", exact=True).first.wait_for(timeout=2000)
                unseen.update(INBOX=0, Sent=3)
                page.locator('header button[title="Refresh"]:visible').first.click()
                rail.locator('[data-imail-unread-count="3"]').wait_for()
                assert inbox.locator("[data-imail-unread-count]").count() == 0
                print("Collapsed folder unread badges and refresh verified")
                for name in ("Sent", "INBOX"):
                    action = rail.get_by_role("button", name=name, exact=True)
                    action.click()
                    assert action.get_attribute("aria-current") == "page"
                assert rail.get_by_role("link", name="Business").get_attribute("href") == "/webmail/mobile/?workspace=business"
                rail.get_by_role("link", name="Other email account").click(trial=True)
                rail.get_by_role("link", name="Business").click(trial=True)
                rail.get_by_role("button", name="Settings").click()
                page.get_by_role("button", name="Close settings").click()
                assert rail.is_visible()
                print("Compact mailbox navigation verified")
                assert sidebar_values == [True]
                # A second browser starts with no local storage.
                fresh = browser.new_context(viewport=viewport, service_workers="block")
                second = fresh.new_page()
                second.route("**/api/v1/**", mailbox)
                second.goto(f"{BASE_URL}/webmail")
                second.get_by_role("button", name="Expand sidebar").wait_for()
                second.get_by_role("button", name="Expand sidebar").click()
                with second.expect_response(lambda r: r.url.endswith("/session") and r.request.method == "DELETE"):
                    second.get_by_title("Sign out", exact=True).click()
                assert logouts == [[True, False]]
                fresh.close()
                page.reload()
                folders.wait_for()
                page.get_by_role("button", name="Collapse sidebar").wait_for()
                assert sidebar_values == [True, False]
                print("Sidebar preference restored across sessions")
            else:
                assert sidebar_values == []
            print("Appearance switch and mailbox-first navigation verified", viewport)
            page.goto(f"{BASE_URL}/webmail/settings#appearance")
            for theme in ("light", "dark", "system"):
                page.emulate_media(color_scheme="dark" if theme == "light" else "light")
                option = page.locator("#appearance .imail-internal-theme-option").filter(
                    has=page.get_by_text(theme.title(), exact=True))
                with page.expect_response(lambda r: r.url.endswith("/appearance") and r.request.method == "PUT"):
                    option.click()
                assert account["theme"] == theme
                page.wait_for_function("""theme => JSON.parse(localStorage.getItem(
                    'ithute-imail-preferences-v4')).theme === theme""", arg=theme)
                page.reload()
                page.wait_for_selector('#appearance [aria-pressed="true"]')
                assert option.get_attribute("aria-pressed") == "true"
                for system in ("light", "dark"):
                    page.emulate_media(color_scheme=system)
                    expected = system if theme == "system" else theme
                    page.wait_for_function("value => document.documentElement.dataset.imailTheme === value", arg=expected)
                print("Saved appearance verified", viewport, theme)
            other = browser.new_context(viewport={"width": 390, "height": 844}, service_workers="block")
            phone = other.new_page()
            phone.route("**/api/v1/**", mailbox)
            phone.goto(f"{BASE_URL}/webmail/settings#appearance")
            phone.wait_for_function("document.documentElement.dataset.imailThemePreference === 'system'")
            with phone.expect_response(lambda r: r.url.endswith("/appearance") and r.request.method == "PUT"):
                phone.locator("#appearance .imail-internal-theme-option").filter(
                    has=phone.get_by_text("Dark", exact=True)).click()
            page.bring_to_front()
            page.evaluate("window.dispatchEvent(new Event('focus'))")
            page.wait_for_function("document.documentElement.dataset.imailThemePreference === 'dark'")
            print("Cross-device appearance verified", viewport)
            other.close()
            context.close()
        browser.close()


if __name__ == "__main__":
    main()
