"""Actual compiled Billing local trial review, unavailable responses and retained receipts."""
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from .browser_controls import (reply, require_visible_review, run_local, sign_in, sign_out,
                               track_compiled_fonts, verify_compiled_fonts)

ROOT = "/api/v1/billing"
BUILD = Path(__file__).resolve().parents[2] / "products/billing/frontend/build/web"
PLAN = "Synthetic 14-day evaluation"


def exercise_browser(origin, tenant, password, login, ident):
    verify_compiled_fonts(BUILD)
    path = f"{ROOT}/tenants/{tenant}/trial-enrollment"
    result = {}

    def exercise(page, origin):
        page.set_viewport_size({"width": 360, "height": 1500})
        loaded_fonts = track_compiled_fonts(page, origin)
        button = lambda label: page.get_by_role("button", name=label, exact=True)
        token = sign_in(page, origin, ROOT, str(tenant), password, login, username="writer")
        loaded_fonts()

        def get(label, endpoint, query=None):
            def matches(response):
                parsed = urlsplit(response.url)
                return (response.url.startswith(origin+"/") and parsed.path == endpoint
                        and response.request.method == "GET"
                        and parse_qs(parsed.query) == {k: [v] for k, v in (query or {}).items()})
            with page.expect_response(matches) as checked:
                button(label).click()
            assert checked.value.status == 200 and "no-store" in checked.value.headers["cache-control"]
            return checked.value.json()

        listing = get("Load local trial", path)
        assert listing["state"] == "eligible" and listing["options"] == [
            {"plan_id": str(ident), "name": PLAN, "code": "fixture-eval", "days": 14}]
        preview = get(f"Review {PLAN} (14 days)", path+"/preview",
                      {"operation": "start", "plan_id": str(ident)})
        assert preview["tenant_id"] == str(tenant) and preview["limits"]["mailboxes"] == 4
        assert preview["limits"]["domains"] == 2 and preview["days"] == 14
        title = PLAN+" · 14 days"
        require_visible_review(page, button("Start reviewed local trial"), (title, "4 mailboxes · 2 domains"))
        button("Back to trial options").click()
        again = get(f"Review {PLAN} (14 days)", path+"/preview",
                    {"operation": "start", "plan_id": str(ident)})
        assert again == preview
        require_visible_review(page, button("Start reviewed local trial"), (title, "4 mailboxes · 2 domains"))
        with reply(page, origin, path, "POST") as started:
            button("Start reviewed local trial").click()
        assert started.value.status == 503
        assert started.value.request.post_data_json == {
            "operation":"start", "plan_id":str(ident), "review":preview["review"]}
        # The response arrives before Flutter applies its next semantics frame.
        # Require the actual recoverable UI and detached mutation control.
        button("Check exact trial receipt").wait_for(state="visible")
        button("Start reviewed local trial").wait_for(state="detached")
        assert not button("Start reviewed local trial").count()
        first = get("Check exact trial receipt", path+"/receipt",
                    {"operation":"start","review_id":preview["review"]})
        assert all(first[k] == v for k, v in preview.items())
        require_visible_review(page, button("Load local trial"), ("Trial started", title))
        active = get("Load local trial", path)
        assert active["state"] == "started" and active["start"] == first and active["can_cancel"]
        cancel = get("Review local trial cancellation", path+"/preview", {"operation":"cancel"})
        assert cancel["prior"] == first["receipt_digest"] and cancel["limits"] == preview["limits"]
        require_visible_review(page, button("Confirm local trial cancellation"),
                               (title, "4 mailboxes · 2 domains", "Original end: "+first["end"]))
        with reply(page, origin, path, "POST") as canceled:
            button("Confirm local trial cancellation").click()
        assert canceled.value.status == 503
        assert canceled.value.request.post_data_json == {"operation":"cancel", "review":cancel["review"]}
        button("Check exact trial receipt").wait_for(state="visible")
        button("Confirm local trial cancellation").wait_for(state="detached")
        assert not button("Confirm local trial cancellation").count()
        second = get("Check exact trial receipt", path+"/receipt",
                     {"operation":"cancel","review_id":cancel["review"]})
        assert all(second[k] == v for k, v in cancel.items())
        assert all(second[k] == first[k] for k in ("subscription_id", "start", "end"))
        require_visible_review(page, button("Load local trial"), ("Trial canceled", title))
        sign_out(page, origin, ROOT, token, login)

        token = sign_in(page, origin, ROOT, str(tenant), password, login, username="writer")
        done = get("Load local trial", path)
        assert done["state"] == "canceled" and done["start"] == first and done["cancellation"] == second
        assert not done["can_cancel"] and not done["options"]
        assert get("Check saved start receipt", path+"/receipt",
                   {"operation":"start","review_id":first["review"]}) == first
        done = get("Load local trial", path)
        assert done["state"] == "canceled"
        assert get("Check saved cancellation receipt", path+"/receipt",
                   {"operation":"cancel","review_id":second["review"]}) == second
        assert not button("Confirm local trial cancellation").count()
        sign_out(page, origin, ROOT, token, login)
        loaded_fonts()
        result.update(start=first, cancel=second)

    run_local(ROOT, (origin,), exercise, [200, 503, 503, 200, 200, 200])
    return result["start"], result["cancel"]
