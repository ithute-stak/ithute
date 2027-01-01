"""Actual loopback compiled application and exact read-only receipt recovery."""
from uuid import UUID

from .browser_controls import (enter_field, reply, require_visible_reference,
                               require_visible_review, run_local, sign_in, sign_out,
                               track_compiled_fonts, verify_compiled_fonts)
from .developer_request_restore import BUILD, FIELDS, ROOT, scope


def exercise_browser(origin, tenant, password, login):
    result = None
    path = scope(tenant)

    def exercise(page, _origin):
        nonlocal result
        page.set_viewport_size({"width": 360, "height": 1500})
        fonts = track_compiled_fonts(page, origin)
        button = lambda label: page.get_by_role("button", name=label, exact=True)
        token = sign_in(page, origin, ROOT, str(tenant), password, login, username="requester")

        def field(label, value):
            control = page.locator(
                f'flt-semantics input[aria-label^="{label}"], flt-semantics textarea[aria-label^="{label}"]')
            control.wait_for(state="visible")
            control.scroll_into_view_if_needed()
            enter_field(page, control, value, obscured=False)

        field("Requested product identifier", FIELDS["product"])
        field("Application reason", FIELDS["justification"])
        button("Review developer application").click()
        confirm = button("Confirm developer application")
        key = require_visible_reference(page, confirm, "Application reference ")
        assert str(UUID(key)) == key and UUID(key).version == 4
        expected = dict(FIELDS, request_id=key)
        labels = ["Requested product: " + FIELDS["product"],
                  "Application reason: " + FIELDS["justification"],
                  "Application reference " + key]
        require_visible_review(page, confirm, ["Review local developer application", *labels])
        with reply(page, origin, path, "POST") as save:
            confirm.press("Enter")
        assert save.value.status == 503 and save.value.request.post_data_json == expected
        check = button("Check developer application receipt")
        check.wait_for(state="visible")
        confirm.wait_for(state="detached")
        require_visible_review(page, check, ["Application unconfirmed. Check its exact receipt before retrying."])
        query = "?request_id=" + key
        with reply(page, origin, path + "/receipt" + query, "GET") as read:
            check.click()
        assert read.value.status == 200 and "no-store" in read.value.headers["cache-control"]
        result = read.value.json()
        assert {k: result[k] for k in expected} == expected
        assert result["status_at_creation"] == "pending" and result["credential_issued"] is False
        assert result["owner_user_id"] == login.resolve(token).subject and result["tenant_id"] == str(tenant)
        visible = ["Recorded developer application", *labels, "Creation audit " + result["audit_id"],
                   "Pending when recorded. This does not show current approval or issue credentials."]
        require_visible_review(page, button("Start another developer application"), visible)
        assert not confirm.count() and not button("Retry exact developer application").count()
        sign_out(page, origin, ROOT, token, login)

        second = sign_in(page, origin, ROOT, str(tenant), password, login, username="requester")
        field("Original application reference", key)
        with reply(page, origin, path + "/receipt" + query, "GET") as again:
            button("Check developer application receipt").click()
        assert again.value.status == 200 and again.value.json() == result
        require_visible_review(page, button("Start another developer application"), visible)
        assert not confirm.count() and not button("Retry exact developer application").count()
        sign_out(page, origin, ROOT, second, login)
        fonts()

    verify_compiled_fonts(BUILD)
    run_local(ROOT, (origin,), exercise, [200, 503, 200, 200, 200])
    assert result is not None
    return result
