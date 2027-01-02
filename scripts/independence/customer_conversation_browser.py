"""Compiled local conversation, exact accessible review and lost-response receipt."""
from uuid import UUID

from .browser_controls import (
    enter_field, reply, require_visible_reference, require_visible_review,
    run_local, sign_in, sign_out, track_compiled_fonts, verify_compiled_fonts,
)
from .customer_request_restore import BUILD, ROOT

BODY = "Browser synthetic support follow-up"


def exercise_browser(origin, tenant, password, login, number, *, expected_status):
    scope = f"{ROOT}/tenants/{tenant}/ticket-conversation"
    result = None

    def exercise(page, _origin):
        nonlocal result
        page.set_viewport_size({"width":360,"height":1500})
        fonts = track_compiled_fonts(page, origin)
        button = lambda label: page.get_by_role("button", name=label, exact=True)
        token = sign_in(page, origin, ROOT, str(tenant), password, login, username="requester")

        def field(label,value):
            control = page.locator(
                f'flt-semantics input[aria-label^="{label}"], flt-semantics textarea[aria-label^="{label}"]')
            control.wait_for(state="visible")
            control.scroll_into_view_if_needed()
            enter_field(page, control, value, obscured=False)

        field("Conversation ticket number", number)
        with reply(page, origin, scope+"?number="+number, "GET") as loaded:
            button("Load support conversation").click()
        assert loaded.value.status == 200
        row = loaded.value.json()
        assert row["ticket_number"] == number and row["status"] == expected_status
        assert row["role"] == "customer" and row["allowed_actions"] == ["reply"]
        field("Conversation message", BODY)
        button("Review conversation action").click()
        confirm = button("Confirm conversation action")
        confirm.wait_for(state="visible")
        key = require_visible_reference(page, confirm, "Action reference: ")
        assert str(UUID(key)) == key and UUID(key).version == 4
        expected = dict(ticket_number=number, request_id=key,
                        review_token=row["review_token"], action="reply", body=BODY)
        labels = ["Review local support action", "Current status: "+expected_status,
                  "Ticket "+number, "Action: reply", "Message: "+BODY,
                  "Action reference: "+key, "Result status: open"]
        require_visible_review(page, confirm, labels)
        with reply(page, origin, scope, "POST") as save:
            confirm.click()
        assert save.value.status == 503 and save.value.request.post_data_json == expected
        check = button("Check recorded conversation action")
        confirm.wait_for(state="detached")
        require_visible_review(page, check, ["Action unconfirmed. Check the recorded action before retrying."])
        query = "?number="+number+"&request_id="+key
        with reply(page, origin, scope+"/receipt"+query,"GET") as read:
            check.click()
        assert read.value.status == 200
        result = read.value.json()
        assert all(result[k] == expected[k] for k in ("ticket_number","request_id","action","body"))
        assert result["recorded"] is True and result["tenant_id"] == str(tenant)
        assert result["actor_id"] == login.resolve(token).subject and result["result_status"] == "open"
        visible = ["Recorded support action","Ticket "+number,"Action: reply","Message: "+BODY,
                   "Action reference: "+key,"Historical result status: open",
                   "Audit reference: "+result["audit_id"]]
        require_visible_review(page,button("Return to support conversation"),visible)
        assert not confirm.count()
        sign_out(page, origin, ROOT, token, login)

        second = sign_in(page, origin, ROOT, str(tenant), password, login, username="requester")
        field("Conversation ticket number",number)
        field("Original conversation action reference",key)
        with reply(page,origin,scope+"/receipt"+query,"GET") as again:
            button("Check recorded conversation action").click()
        assert again.value.status == 200 and again.value.json() == result
        require_visible_review(page,button("Return to support conversation"),visible)
        assert not confirm.count()
        sign_out(page,origin,ROOT,second,login)
        fonts()

    verify_compiled_fonts(BUILD)
    run_local(ROOT,(origin,),exercise,[200,503,200,200,200])
    assert result is not None
    return result
