"""Compiled customer-facing request acceptance against actual loopback service."""
from uuid import UUID

from .browser_controls import (enter_field, reply, require_visible_reference,
                               require_visible_review, run_local,
                               sign_in, sign_out, track_compiled_fonts, verify_compiled_fonts)
from .customer_request_restore import BUILD, FIELDS, ROOT, request_path


def exercise_browser(origin, tenant, password, login):
    result = None
    scope = request_path(tenant)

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

        field("Support subject", FIELDS["subject"])
        field("Support category", FIELDS["category"])
        field("Support description", FIELDS["description"])
        button("Review support request").click()
        confirm = button("Confirm support request")
        confirm.wait_for(state="visible")
        # SelectableText may expose the label as Chromium's AX name/value
        # or real semantics text, rather than an aria-label on the wrapper.
        # Discover only the exact visibly rendered UUIDv4, never API data.
        request_id = require_visible_reference(page, confirm, "Request reference ")
        assert str(UUID(request_id)) == request_id and UUID(request_id).version == 4
        expected = dict(FIELDS, request_id=request_id)
        labels = ["Review local support request", "Subject: " + FIELDS["subject"],
                  "Category: " + FIELDS["category"], "Description: " + FIELDS["description"],
                  "Priority: normal", "Request reference " + request_id]
        require_visible_review(page, confirm, labels)
        with reply(page, origin, scope, "POST") as save:
            confirm.click()
        assert save.value.status == 503 and save.value.request.post_data_json == expected
        check = button("Check recorded support request")
        check.wait_for(state="visible")
        confirm.wait_for(state="detached")
        require_visible_review(page, check, [
            "Request unconfirmed. Check the recorded request before retrying."
        ])
        query = "?request_id=" + request_id
        with reply(page, origin, scope + "/receipt" + query, "GET") as read:
            check.click()
        assert read.value.status == 200
        result = read.value.json()
        assert {k: result[k] for k in expected} == expected
        assert result["created"] is True and result["tenant_id"] == str(tenant)
        assert result["requester_id"] == login.resolve(token).subject
        visible = ["Recorded support request", "Ticket " + result["ticket_number"],
                   *labels[1:], "Creation reference " + result["audit_id"]]
        require_visible_review(page, button("Start another support request"), visible)
        assert not confirm.count()
        assert not button("Retry exact support request").count()
        sign_out(page, origin, ROOT, token, login)

        second = sign_in(page, origin, ROOT, str(tenant), password, login, username="requester")
        field("Original request reference", request_id)
        with reply(page, origin, scope + "/receipt" + query, "GET") as again:
            button("Check recorded support request").click()
        assert again.value.status == 200 and again.value.json() == result
        require_visible_review(page, button("Start another support request"), visible)
        assert not confirm.count()
        sign_out(page, origin, ROOT, second, login)
        fonts()

    verify_compiled_fonts(BUILD)
    run_local(ROOT, (origin,), exercise, [200, 503, 200, 200, 200])
    assert result is not None
    return result
