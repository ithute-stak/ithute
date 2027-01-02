"""Compiled applicant request, independent review and local status recovery."""
from .browser_controls import (
    enter_field, reply, require_visible_review, run_local, sign_in, sign_out,
    track_compiled_fonts, verify_compiled_fonts,
)
from .customer_onboarding_restore import BUILD, ROOT, FIELDS, path


def exercise_browser(origin, tenant, applicant_password, reviewer_password, login,
                     plans, after_pending, after_approval):
    scope = path(tenant)+"/request"
    review_path = path(tenant)+"/review"

    def exercise(page, _origin):
        page.set_viewport_size({"width": 360, "height": 1500})
        fonts = track_compiled_fonts(page, origin)
        button = lambda name: page.get_by_role("button", name=name, exact=True)

        def field(label, value):
            control = page.locator(f'flt-semantics input[aria-label^="{label}"]')
            control.wait_for(state="visible")
            control.scroll_into_view_if_needed()
            enter_field(page, control, value, obscured=False)

        applicant = sign_in(page, origin, ROOT, str(tenant), applicant_password,
                            login, username="applicant")
        check = button("Check my application")
        with reply(page, origin, scope, "GET") as initial:
            check.click()
        assert initial.value.status == 200 and initial.value.json() == {
            "status":"not_submitted", "tenant_id":str(tenant),
            "applicant":login.resolve(applicant).subject,
        }
        field("Application company name", FIELDS["company_name"])
        field("Application plan code", FIELDS["plan_code"])
        terms = page.get_by_role("checkbox",
            name="I accept the required Terms of Service and Acceptable Use Policy", exact=True)
        terms.scroll_into_view_if_needed()
        terms.click()
        button("Review application request").click()
        confirm = button("Confirm application request")
        labels = ["Company: " + FIELDS["company_name"], "Requested plan: " + FIELDS["plan_code"]]
        require_visible_review(page, confirm, ["Review application request details",
            *labels, "Terms accepted"])
        with reply(page, origin, scope, "POST") as save:
            confirm.click()
        assert save.value.status == 503 and save.value.request.post_data_json == FIELDS
        confirm.wait_for(state="detached")
        require_visible_review(page, check, [
            "Application unconfirmed. Check the recorded application before retrying."])
        plans.offline = True
        calls = plans.calls
        with reply(page, origin, scope, "GET") as recovered:
            check.click()
        assert recovered.value.status == 200
        pending = recovered.value.json()
        assert pending["status"] == "pending" and pending["trial_days"] is None
        assert pending["submission_verified"] is True
        assert all(pending[k] == FIELDS[k] for k in ("company_name", "plan_code"))
        assert pending["applicant"] == login.resolve(applicant).subject
        assert plans.calls == calls
        reference = pending["submission_reference"]
        require_visible_review(page, check, [
            "Recorded customer application", *labels, "Application status: pending",
            "Submission reference " + reference,
            "Awaiting independent approval; no trial requested."])
        assert not confirm.count() and not button("Retry exact application request").count()
        created = after_pending(pending)
        sign_out(page, origin, ROOT, applicant, login)

        # Independently authorized reviewer deliberately confirms the same
        # tenant, applicant, company, plan and current synthetic trial terms.
        plans.offline = False
        owner = sign_in(page, origin, ROOT, str(tenant), reviewer_password,
                        login, username="reviewer")
        assert not check.count()
        with reply(page, origin, review_path, "GET") as read:
            button("Load application").click()
        assert read.value.status == 200
        proposal = read.value.json()
        assert proposal["applicant"] == pending["applicant"]
        assert proposal["company_name"] == pending["company_name"]
        assert proposal["plan_code"] == pending["plan_code"]
        assert proposal["trial_days"] == 21 and proposal["status"] == "pending"
        button("Approve").click()
        decision = button("Confirm approval")
        decision.wait_for(state="visible")
        require_visible_review(page, decision, [FIELDS["company_name"],
            "Plan · " + FIELDS["plan_code"], "Approval requests a 21-day trial."])
        with reply(page, origin, review_path, "POST") as approve:
            decision.click()
        assert approve.value.status == 200
        assert approve.value.request.post_data_json == dict(proposal, status="approved")
        assert approve.value.json()["status"] == "approved"
        sign_out(page, origin, ROOT, owner, login)

        plans.offline = True
        calls = plans.calls
        fresh = sign_in(page, origin, ROOT, str(tenant), applicant_password,
                        login, username="applicant")
        with reply(page, origin, scope, "GET") as current:
            check.click()
        assert current.value.status == 200
        approved = current.value.json()
        assert approved["status"] == "approved" and approved["trial_days"] == 21
        assert approved["submission_reference"] == reference
        assert approved["applicant"] == pending["applicant"] and approved["submission_verified"]
        assert plans.calls == calls
        require_visible_review(page, check, ["Recorded customer application", *labels,
            "Application status: approved", "Submission reference " + reference,
            "Local trial request: 21 days; not activated."])
        assert not confirm.count()
        after_approval(created, approved)
        sign_out(page, origin, ROOT, fresh, login)
        fonts()

    verify_compiled_fonts(BUILD)
    run_local(ROOT, (origin,), exercise, [200,503,200,200,200,200,200,200])


def exercise_profile_browser(origin, tenant, password, login):
    from .browser_controls import replace_focused_field, require_visible_reference
    from uuid import UUID
    profile_path = f"{ROOT}/tenants/{tenant}/profile/review"
    result = None

    def exercise(page, _origin):
        nonlocal result
        page.set_viewport_size({"width": 360, "height": 1500})
        fonts = track_compiled_fonts(page, origin)
        button = lambda label: page.get_by_role("button", name=label, exact=True)
        token = sign_in(page, origin, ROOT, str(tenant), password, login, username="profile_editor")
        with reply(page, origin, profile_path, "GET") as initial:
            button("Load company details").click()
        assert initial.value.status == 200
        previous = initial.value.json()
        assert previous["profile"]["city"] == "Maseru"
        city = page.locator('flt-semantics input[aria-label^="Profile City"]')
        city.wait_for(state="visible")
        city.scroll_into_view_if_needed()
        city.click()
        replace_focused_field(page, "Maseru", "Hlotse")
        button("Review profile changes").click()
        confirm = button("Confirm profile updates")
        confirm.wait_for(state="visible")
        key = require_visible_reference(page, confirm, "Profile request reference ")
        assert UUID(key).version == 4 and str(UUID(key)) == key
        require_visible_review(page, confirm, ["Review exact profile updates",
            "City: from Maseru to Hlotse", "Profile request reference "+key])
        expected = dict(request_id=key,review_token=previous["review_token"],changes={"city":"Hlotse"})
        with reply(page, origin, profile_path, "POST") as saved:
            confirm.click()
        assert saved.value.status == 503 and saved.value.request.post_data_json == expected
        check = button("Check recorded profile update")
        confirm.wait_for(state="detached")
        require_visible_review(page, check, ["Profile update unconfirmed. Check the stored reference before retrying."])
        query = "?request_id="+key
        with reply(page, origin, profile_path+"/receipt"+query, "GET") as recovered:
            check.click()
        assert recovered.value.status == 200
        result = recovered.value.json()
        assert result["profile"] == dict(previous["profile"],city="Hlotse")
        assert result["revision"] == previous["revision"]+1 and result["profile_id"] == previous["profile_id"]
        assert result["request_id"] == key and result["actor_id"] == login.resolve(token).subject
        visible = ["Verified current company profile", "City: Hlotse",
                   "Profile request reference "+key, "Profile audit reference "+result["audit_id"],
                   "Contact phone: fixture-contact", "Tax number: synthetic-tax"]
        require_visible_review(page, button("Load company details"), visible)
        assert not confirm.count() and not button("Retry exact profile update").count()
        sign_out(page, origin, ROOT, token, login)
        fresh = sign_in(page, origin, ROOT, str(tenant), password, login, username="profile_editor")
        control = page.locator('flt-semantics input[aria-label^="Original profile request reference"]')
        control.wait_for(state="visible")
        control.scroll_into_view_if_needed()
        enter_field(page,control,key,obscured=False)
        with reply(page,origin,profile_path+"/receipt"+query,"GET") as again:
            check.click()
        assert again.value.status == 200 and again.value.json() == result
        require_visible_review(page,button("Load company details"),visible)
        sign_out(page,origin,ROOT,fresh,login)
        fonts()

    verify_compiled_fonts(BUILD)
    run_local(ROOT,(origin,),exercise,[200,503,200,200,200])
    assert result is not None
    return result
