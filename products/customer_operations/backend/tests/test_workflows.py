from unittest import TestCase
from uuid import UUID, uuid4
from time import time
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool
from ithute_shared import ProductSession
from ithute_customer_operations import create_app
from ithute_customer_operations.service import Customers, Plan, ProductReference
from ithute_customer_operations.storage import (
    Base,
    Account,
    TrialRequest,
    AuditLog,
    Notification,
    Application,
)


class CustomerCases(TestCase):
    def setUp(self):
        engine = create_engine(
            "sqlite://",
            connect_args={"check_same_thread": False},
            poolclass=StaticPool,
            execution_options={"schema_translate_map": {"customer_operations": None}},
        )
        Base.metadata.create_all(engine)
        self.sessions = sessionmaker(engine)
        self.tenant, self.other, self.staff, user = uuid4(), uuid4(), uuid4(), uuid4()
        with self.sessions.begin() as db:
            db.add_all(Account(tenant_id=t) for t in (self.tenant, self.other))
        self.alternate = uuid4()
        self.plan = Plan(self.tenant, "business", True, False)
        self.ref = ProductReference(self.tenant, "imail", uuid4())
        self.available_staff = lambda t, u: t == self.tenant and u == self.staff
        service = Customers(
            self.sessions,
            lambda *_: self.plan,
            lambda *_: self.ref,
            lambda t, u: self.available_staff(t, u),
        )

        async def verify(token):
            if token not in {
                "member",
                "owner",
                "other",
                "applicant",
                "self",
                "billing",
                "owner_only",
                "alternate",
                "applicant_peer",
                "apply_only",
                "billing_peer",
                "billing_only",
            }:
                return None
            tenant = self.other if token == "other" else self.tenant
            actor = self.staff if token in {"owner", "other", "owner_only"} else user
            rights = {"customer.read"}
            if token in {"alternate", "applicant_peer", "billing_peer"}:
                actor = self.alternate
            if token in ("owner", "other", "self", "alternate"):
                rights.add("platform.owner")
            if token in ("self", "applicant", "applicant_peer"):
                rights.add("customer.apply")
            if token == "owner_only":
                rights = {"platform.owner"}
            if token == "apply_only":
                rights = {"customer.apply"}
            if token in {"billing", "billing_peer"}:
                rights.add("billing.manage")
            if token == "billing_only":
                rights = {"billing.manage"}
            return ProductSession(
                "customer_operations",
                str(actor),
                str(tenant),
                frozenset(rights),
                int(time()) + 120,
            )

        self.c = self.enterContext(
            TestClient(create_app(verify=verify, service=service))
        )
        self.login("member")
        self.root = f"/api/v1/customer_operations/tenants/{self.tenant}"
        self.app = self.root + "/application"
        self.data = dict(
            company_name="Fixture", plan_code="business", terms_accepted=True
        )

    def login(self, token):
        self.c.headers["Authorization"] = "Bearer " + token

    def ticket(self):
        result = self.c.post(
            self.root + "/tickets",
            json=dict(subject="Service help", description="Check this service please"),
        )
        self.assertEqual(result.status_code, 201, result.text)
        return self.root + "/tickets/" + result.json()["id"]

    def test_profile(self):
        path = self.root + "/profile"
        details = dict(
            country="Botswana",
            billing_email="billing@example.com",
            tax_number="synthetic",
            phone="fixture",
        )
        self.assertEqual(self.c.patch(path, json=details).status_code, 403)
        self.login("billing")
        self.assertEqual(self.c.patch(path, json=details).status_code, 200)
        updated = self.c.patch(path, json={"city": "Gaborone"}).json()
        self.assertEqual({key: updated[key] for key in details}, details)
        self.assertIsNone(self.c.patch(path, json={"phone": None}).json()["phone"])

    def test_reviewed_profile_preserves_omitted_values_and_current_receipt(self):
        from ithute_customer_operations.storage import CustomerProfile
        path = self.root + "/profile/review"
        for token in ("member", "billing_only", "owner", "other"):
            self.login(token)
            self.assertEqual(self.c.get(path).status_code, 403)
        self.login("billing")
        original = dict(country="Lesotho", billing_email="billing@example.com",
                        phone="fixture", tax_number="synthetic",
                        address_line1="Synthetic street", city="Maseru")
        self.assertEqual(self.c.patch(self.root + "/profile", json=original).status_code, 200)
        review = self.c.get(path).json()
        self.assertEqual(review["revision"], 1)
        self.assertEqual(review["profile"]["phone"], "fixture")
        key = str(uuid4())
        request = dict(request_id=key, review_token=review["review_token"],
                       changes={"city":"Hlotse", "phone":None})
        for changes in ({}, {"country":None}, {"unknown":"bad"}, {"city":"Maseru"}):
            self.assertEqual(self.c.post(path, json=dict(request,changes=changes)).status_code, 422)
        response = self.c.post(path, json=request)
        self.assertEqual(response.status_code, 200, response.text)
        stored = response.json()
        self.assertEqual(stored["profile_id"], review["profile_id"])
        self.assertEqual(stored["revision"], 2)
        self.assertEqual(stored["profile"], dict(review["profile"], city="Hlotse", phone=None))
        self.assertEqual(self.c.get(path+"/receipt", params={"request_id":key}).json(), stored)
        self.assertEqual(self.c.post(path,json=request).json(), stored)
        self.assertEqual(self.c.post(path,json=dict(request,changes={"city":"Changed"})).status_code,409)
        self.login("billing_peer")
        self.assertEqual(self.c.get(path+"/receipt",params={"request_id":key}).status_code,404)
        self.assertEqual(self.c.post(path,json=request).status_code,409)
        self.login("billing")
        stale = self.c.get(path).json()
        self.assertEqual(self.c.patch(self.root+"/profile",json={"city":"Other"}).status_code,200)
        self.assertEqual(self.c.patch(self.root+"/profile",json={"city":"Hlotse"}).status_code,200)
        self.assertEqual(self.c.get(path+"/receipt",params={"request_id":key}).status_code,409)
        self.assertEqual(self.c.post(path,json=request).status_code,409)
        self.assertEqual(self.c.post(path,json=dict(request,request_id=str(uuid4()),
            review_token=stale["review_token"],changes={"city":"Leribe"})).status_code,409)
        with self.sessions() as db:
            profile = db.scalars(select(CustomerProfile)).one()
            self.assertEqual(str(profile.id), review["profile_id"])
            self.assertEqual(profile.city,"Hlotse")
            self.assertIsNone(profile.phone)
            self.assertEqual(profile.tax_number,"synthetic")
            self.assertEqual(len(list(db.scalars(select(AuditLog)))),4)

    def test_reviewed_profile_absent_virtual_state_and_invalid_receipt_history(self):
        path = self.root+"/profile/review"
        self.login("billing")
        initial = self.c.get(path).json()
        self.assertIsNone(initial["profile_id"])
        self.assertEqual(initial["revision"],0)
        key = str(uuid4())
        body = dict(request_id=key,review_token=initial["review_token"],changes={"city":"Synthetic"})
        saved = self.c.post(path,json=body)
        self.assertEqual(saved.status_code,200,saved.text)
        self.assertEqual(saved.json()["profile"]["country"],"Lesotho")
        with self.sessions.begin() as db:
            event = db.scalar(select(AuditLog).where(AuditLog.action=="customer.profile.update.reviewed"))
            event.resource_id = key+":not-a-digest"
        self.assertEqual(self.c.get(path+"/receipt",params={"request_id":key}).status_code,409)
        self.assertEqual(self.c.post(path,json=body).status_code,409)

    def test_approval(self):
        self.login("applicant")
        self.assertEqual(
            self.c.post(
                self.app, json=dict(self.data, terms_accepted=False)
            ).status_code,
            422,
        )
        self.assertEqual(self.c.post(self.app, json=self.data).status_code, 201)
        with self.sessions() as db:
            self.assertIsNone(db.scalar(select(TrialRequest)))

        def approve():
            return self.c.put(self.app + "/decision", json={"status": "approved"})

        self.assertEqual(approve().status_code, 403)
        self.login("self")
        self.assertEqual(approve().status_code, 403)
        self.login("owner")
        for _ in range(2):
            self.assertEqual(approve().status_code, 200)
        with self.sessions() as db:
            self.assertEqual(db.scalars(select(TrialRequest)).one().period_days, 14)
            self.assertEqual(
                list(db.scalars(select(AuditLog.action))).count(
                    "customer.application.approved"
                ),
                1,
            )

    def test_applicant_reviewed_submission_and_independent_trial_status(self):
        from ithute_customer_operations.application_request import creation_reference
        path = self.app + "/request"
        for token in ("member", "owner", "owner_only", "apply_only", "other"):
            self.login(token)
            self.assertEqual(self.c.get(path).status_code, 403)
            self.assertEqual(self.c.post(path, json=self.data).status_code, 403)
        self.login("applicant")
        initial = self.c.get(path)
        self.assertEqual(initial.status_code, 200)
        empty = initial.json()
        self.assertEqual(empty["status"], "not_submitted")
        self.assertEqual(empty["tenant_id"], str(self.tenant))
        for body in (dict(self.data, terms_accepted=False),
                     dict(self.data, terms_accepted="true"),
                     dict(self.data, unexpected="reject")):
            self.assertEqual(self.c.post(path, json=body).status_code, 422)
        self.plan = None
        self.assertEqual(self.c.post(path, json=self.data).status_code, 409)
        self.assertEqual(self.c.get(path).json(), empty)
        self.plan = Plan(self.tenant, "business", True, False, 21)
        response = self.c.post(path, json=dict(self.data, plan_code=" BUSINESS "))
        self.assertEqual(response.status_code, 200, response.text)
        pending = response.json()
        self.assertTrue(pending["submission_verified"])
        self.assertEqual(pending["status"], "pending")
        self.assertEqual(pending["plan_code"], "business")
        event = creation_reference(self.tenant, UUID(empty["applicant"]),
                                   "Fixture", "business")
        self.assertEqual(pending["submission_reference"], str(event))
        self.assertIsNone(pending["trial_days"])
        self.assertEqual(self.c.post(path, json=self.data).json(), pending)
        self.assertEqual(self.c.post(path, json=dict(self.data, company_name="Different")).status_code, 409)
        self.assertEqual(self.c.post(self.app, json=self.data).status_code, 409)
        self.login("applicant_peer")
        self.assertEqual(self.c.get(path).status_code, 404)
        self.assertEqual(self.c.post(path, json=self.data).status_code, 404)
        self.login("self")
        self.assertEqual(self.c.get(self.app + "/review").status_code, 403)
        self.login("owner")
        review = self.c.get(self.app + "/review").json()
        self.assertEqual(review["trial_days"], 21)
        result = self.c.post(self.app + "/review", json=dict(review, status="approved"))
        self.assertEqual(result.status_code, 200, result.text)
        self.login("applicant")
        self.plan = None
        approved = self.c.get(path).json()
        self.assertEqual(approved["status"], "approved")
        self.assertEqual(approved["trial_days"], 21)
        self.assertEqual(approved["submission_reference"], pending["submission_reference"])
        self.assertEqual(self.c.post(path, json=self.data).json(), approved)
        with self.sessions() as db:
            self.assertEqual(len(list(db.scalars(select(Application)))), 1)
            self.assertEqual(len(list(db.scalars(select(TrialRequest)))), 1)
            self.assertEqual(len(list(db.scalars(select(AuditLog)))), 2)
            self.assertEqual(len(list(db.scalars(select(Notification)))), 1)

    def test_applicant_legacy_rejection_and_unverified_submission(self):
        path = self.app + "/request"
        self.login("applicant")
        self.assertEqual(self.c.post(self.app, json=self.data).status_code, 201)
        pending = self.c.get(path).json()
        self.assertFalse(pending["submission_verified"])
        self.assertIsNone(pending["submission_reference"])
        self.assertEqual(self.c.post(path, json=self.data).status_code, 409)
        self.login("owner")
        self.assertEqual(self.c.put(self.app + "/decision",
            json={"status": "rejected", "reason": "Incomplete"}).status_code, 200)
        self.login("applicant")
        rejected = self.c.get(path).json()
        self.assertEqual(rejected["status"], "rejected")
        self.assertEqual(rejected["reason"], "Incomplete")
        self.assertIsNone(rejected["trial_days"])
        self.assertFalse(rejected["submission_verified"])
        with self.sessions.begin() as db:
            event = db.scalar(select(AuditLog).where(AuditLog.action == "customer.application.create"))
            db.delete(event)
        self.assertEqual(self.c.get(path).status_code, 409)
        self.assertEqual(self.c.post(path, json=self.data).status_code, 409)

    def test_applicant_missing_or_changed_history_never_replayed(self):
        path = self.app + "/request"
        self.login("applicant")
        self.assertEqual(self.c.post(path, json=self.data).status_code, 200)
        with self.sessions.begin() as db:
            row = db.get(Application, self.tenant)
            row.company_name = "Changed outside the workflow"
        changed = self.c.get(path).json()
        self.assertFalse(changed["submission_verified"])
        self.assertEqual(self.c.post(path, json=self.data).status_code, 409)
        self.assertEqual(self.c.post(path, json=dict(self.data,
            company_name="Changed outside the workflow")).status_code, 409)
        with self.sessions.begin() as db:
            row = db.get(Application, self.tenant)
            db.delete(row)
        self.assertEqual(self.c.get(path).status_code, 409)
        self.assertEqual(self.c.post(path, json=self.data).status_code, 409)

    def test_ineligible(self):
        self.login("applicant")
        for self.plan in [
            None,
            Plan(self.other, "business", True, False),
            Plan(self.tenant, "business", True, True),
            Plan(self.tenant, "business", False, False),
        ]:
            self.assertEqual(self.c.post(self.app, json=self.data).status_code, 409)

    def test_reject(self):
        self.login("applicant")
        self.c.post(self.app, json=self.data)
        self.login("owner")
        path = self.app + "/decision"
        self.assertEqual(self.c.put(path, json={"status": "rejected"}).status_code, 422)
        self.assertEqual(
            self.c.put(
                path, json={"status": "rejected", "reason": "Incomplete"}
            ).status_code,
            200,
        )
        self.assertEqual(self.c.put(path, json={"status": "approved"}).status_code, 409)
        with self.sessions() as db:
            self.assertIsNone(db.scalar(select(TrialRequest)))

    def test_privacy(self):
        path = self.ticket()
        self.assertEqual(
            self.c.post(path + "/notes", json={"body": "private"}).status_code, 403
        )
        self.login("owner")
        self.assertEqual(
            self.c.post(path + "/notes", json={"body": "private"}).status_code, 201
        )
        self.assertIn("private", self.c.get(path).text)
        self.assertEqual(
            self.c.patch(path, json={"assigned_to_user_id": str(uuid4())}).status_code,
            409,
        )
        self.assertEqual(
            self.c.patch(
                path, json={"status": "closed", "assigned_to_user_id": str(self.staff)}
            ).status_code,
            200,
        )
        self.login("member")
        self.assertNotIn("private", self.c.get(path).text)
        self.assertEqual(
            self.c.post(path + "/messages", json={"body": "Follow up"}).status_code, 201
        )
        row = self.c.get(path).json()
        self.assertEqual(row["status"], "open")
        self.assertIsNone(row["closed_at"])
        self.assertEqual(len(row["messages"]), 1)

    def test_isolation(self):
        path = self.ticket()
        self.login("other")
        self.assertEqual(self.c.get(path).status_code, 403)
        other = path.replace(str(self.tenant), str(self.other))
        self.assertEqual(self.c.get(other).status_code, 404)
        self.assertEqual(
            self.c.patch(other, json={"status": "closed"}).status_code, 404
        )
        self.assertEqual(
            self.c.post(other + "/messages", json={"body": "test"}).status_code, 404
        )
        self.assertEqual(self.c.get(other + "/context").status_code, 404)

    def test_context(self):
        path = self.ticket() + "/context"
        self.login("owner")
        body = dict(product="imail", reference=str(self.ref.reference))
        self.assertEqual(
            self.c.put(path, json=dict(body, product="billing")).status_code, 404
        )
        self.assertEqual(self.c.put(path, json=body).status_code, 200)
        self.assertEqual(self.c.get(path).json()["reference"], body["reference"])
        self.login("member")
        self.assertEqual(self.c.get(path).status_code, 403)

    def test_notification(self):
        self.ticket()
        path = self.root + "/notifications"
        key = self.c.get(path).json()["items"][0]["id"]
        self.assertTrue(self.c.post(path + "/" + key + "/read").json()["read"])
        self.login("owner")
        self.assertEqual(self.c.get(path).json()["items"], [])

    def test_incidents(self):
        body = dict(
            title="Test disruption", summary="Synthetic impact only", impact="critical"
        )
        path = self.root + "/incidents"
        self.assertEqual(self.c.post(path, json=body).status_code, 403)
        self.login("owner")
        key = self.c.post(path, json=body).json()["id"]
        self.assertEqual(
            self.c.get(self.root + "/status").json()["status"], "major_outage"
        )
        self.login("other")
        self.assertEqual(
            self.c.get(
                self.root.replace(str(self.tenant), str(self.other)) + "/status"
            ).json()["incidents"],
            [],
        )
        self.login("owner")
        self.assertEqual(
            self.c.patch(path + "/" + key, json={"status": "resolved"}).status_code, 200
        )
        self.assertEqual(
            self.c.get(self.root + "/status").json()["status"], "operational"
        )

    def test_recorded_review_requires_both_grants_and_never_reissues_a_trial(self):
        self.login("applicant")
        self.assertEqual(self.c.post(self.app, json=self.data).status_code, 201)
        path = self.app + "/review"
        status = path + "/status"
        for token in ("other", "member", "applicant", "self", "owner_only"):
            self.login(token)
            self.assertEqual(self.c.get(status).status_code, 403)
        self.login("owner")
        self.plan = Plan(self.tenant, "business", True, False, 21)
        proposal = self.c.get(path).json()
        from unittest.mock import Mock

        for denied in ("customer.read", "platform.owner"):
            self.c.app.state.access.licenses = Mock(
                permits=Mock(side_effect=lambda tenant, key: key != denied)
            )
            self.assertEqual(self.c.get(status).status_code, 403)
        self.c.app.state.access.licenses = None
        pending = self.c.get(status).json()
        self.assertEqual(pending, dict(proposal, trial_days=None, reviewed_by_me=False))
        self.assertEqual(
            self.c.post(path, json=dict(proposal, status="approved")).status_code, 200
        )
        self.plan = None
        for _ in range(2):
            response = self.c.get(status)
            self.assertEqual(response.status_code, 200)
            self.assertIn("no-store", response.headers["cache-control"])
            self.assertEqual(
                response.json(), dict(proposal, status="approved", reviewed_by_me=True)
            )
        self.login("alternate")
        self.assertEqual(
            self.c.get(status).json(),
            dict(proposal, status="approved", reviewed_by_me=False),
        )
        with self.sessions.begin() as db:
            self.assertEqual(len(db.scalars(select(AuditLog)).all()), 2)
            trial = db.scalars(select(TrialRequest)).one()
            self.assertEqual(trial.period_days, 21)
            trial.plan_code = "other"
        self.assertEqual(self.c.get(status).status_code, 409)
        with self.sessions.begin() as db:
            db.delete(db.scalars(select(TrialRequest)).one())
        self.assertEqual(self.c.get(status).status_code, 409)

    def test_review_status_refuses_ambiguous_audit_and_omits_rejection_details(self):
        self.login("applicant")
        self.c.post(self.app, json=self.data)
        self.login("owner")
        path = self.app + "/review"
        status = path + "/status"
        proposal = self.c.get(path).json()
        decision = dict(
            proposal, status="rejected", reason="Synthetic reason", trial_days=None
        )
        self.assertEqual(self.c.post(path, json=decision).status_code, 200)
        self.assertEqual(
            self.c.get(status).json(),
            dict(proposal, status="rejected", trial_days=None, reviewed_by_me=True),
        )
        event = select(AuditLog).where(
            AuditLog.action == "customer.application.rejected"
        )
        with self.sessions.begin() as db:
            db.scalar(event).actor_user_id = self.alternate
        self.assertEqual(self.c.get(status).status_code, 409)
        with self.sessions.begin() as db:
            db.scalar(event).actor_user_id = self.staff
            db.add(
                AuditLog(
                    tenant_id=self.tenant,
                    actor_user_id=self.staff,
                    action="customer.application.rejected",
                    resource_type="application",
                    resource_id=str(self.tenant),
                )
            )
        self.assertEqual(self.c.get(status).status_code, 409)
        with self.sessions.begin() as db:
            for row in db.scalars(event):
                db.delete(row)
        self.assertEqual(self.c.get(status).status_code, 409)

    def test_review_rechecks_licensed_access_on_read_write_and_retry(self):
        from unittest.mock import Mock

        self.login("applicant")
        self.assertEqual(self.c.post(self.app, json=self.data).status_code, 201)
        self.login("owner")
        path = self.app + "/review"
        decision = dict(self.c.get(path).json(), status="approved")
        access = self.c.app.state.access

        def denied():
            self.assertEqual(self.c.get(path).status_code, 403)
            self.assertEqual(self.c.post(path, json=decision).status_code, 403)
            self.assertEqual(self.c.get(path + "/status").status_code, 403)

        self.login("owner_only")
        denied()
        self.login("owner")
        for permission in ("platform.owner", "customer.read"):
            access.licenses = Mock(
                permits=Mock(side_effect=lambda tenant, key: key != permission)
            )
            denied()
        access.licenses = None
        with self.sessions() as db:
            self.assertEqual(db.get(Application, self.tenant).status, "pending")
            self.assertIsNone(db.scalar(select(TrialRequest)))
            self.assertEqual(len(db.scalars(select(AuditLog)).all()), 1)
        self.assertEqual(self.c.post(path, json=decision).status_code, 200)
        self.login("owner_only")
        denied()

    def test_review_refuses_inconsistent_history_before_writing_or_replaying(self):
        self.login("applicant")
        self.assertEqual(self.c.post(self.app, json=self.data).status_code, 201)
        self.login("owner")
        path = self.app + "/review"
        decision = dict(self.c.get(path).json(), status="approved")
        with self.sessions.begin() as db:
            event = db.scalars(select(AuditLog)).one()
            original = event.actor_user_id
            event.actor_user_id = self.alternate
        self.assertEqual(self.c.post(path, json=decision).status_code, 409)
        self.assertEqual(self.c.get(path).status_code, 409)
        with self.sessions.begin() as db:
            self.assertEqual(db.get(Application, self.tenant).status, "pending")
            self.assertIsNone(db.scalar(select(TrialRequest)))
            db.scalars(select(AuditLog)).one().actor_user_id = original
        self.assertEqual(self.c.post(path, json=decision).status_code, 200)
        with self.sessions.begin() as db:
            event = db.scalars(
                select(AuditLog).where(
                    AuditLog.action == "customer.application.approved"
                )
            ).one()
            event.actor_user_id = self.alternate
        self.assertEqual(self.c.post(path, json=decision).status_code, 409)
        self.assertEqual(self.c.get(path).status_code, 409)

    def test_only_recorded_reviewer_can_replay_rejection(self):
        self.login("applicant")
        self.assertEqual(self.c.post(self.app, json=self.data).status_code, 201)
        self.login("owner")
        path = self.app + "/review"
        decision = dict(
            self.c.get(path).json(),
            status="rejected",
            trial_days=None,
            reason="Synthetic reason",
        )
        for _ in range(2):
            self.assertEqual(self.c.post(path, json=decision).status_code, 200)
        self.login("alternate")
        denied = self.c.post(path, json=decision)
        self.assertEqual(denied.status_code, 409)
        self.assertNotIn(decision["reason"], denied.text)
        self.assertFalse(self.c.get(path + "/status").json()["reviewed_by_me"])
        with self.sessions() as db:
            self.assertIsNone(db.scalar(select(TrialRequest)))
            self.assertEqual(db.get(Application, self.tenant).reviewer, self.staff)
            self.assertEqual(len(db.scalars(select(AuditLog)).all()), 2)
            notice = db.scalars(select(Notification)).one()
            self.assertEqual(notice.title, "Application reviewed")

    def test_reviewed_terms_and_owner_match(self):
        self.login("applicant")
        self.assertEqual(self.c.post(self.app, json=self.data).status_code, 201)
        path = self.app + "/review"
        for token in ("member", "self"):
            self.login(token)
            self.assertEqual(self.c.get(path).status_code, 403)
        self.login("owner")
        self.plan = Plan(self.tenant, "business", True, False, 21)
        response = self.c.get(path)
        self.assertIn("no-store", response.headers["cache-control"])
        decision = dict(response.json(), status="approved")
        self.assertEqual(decision["trial_days"], 21)
        for field, value in [
            ("tenant_id", str(self.other)),
            ("applicant", str(self.staff)),
            ("company_name", "Wrong"),
            ("plan_code", "another"),
            ("trial_days", 17),
            ("created_at", "2001-01-01T00:00:00Z"),
        ]:
            self.assertEqual(
                self.c.post(path, json={**decision, field: value}).status_code, 409
            )
        for days in (False, -1, 0, 2**31):
            self.plan = Plan(self.tenant, "business", True, False, days)
            self.assertIsNone(self.c.get(path).json()["trial_days"])
            self.assertEqual(self.c.post(path, json=decision).status_code, 409)
        with self.sessions() as db:
            self.assertIsNone(db.scalar(select(TrialRequest)))
        self.plan = Plan(self.tenant, "business", True, False, 21)
        for _ in range(2):
            self.assertEqual(
                self.c.post(path, json=decision).json()["status"], "approved"
            )
        self.assertEqual(
            self.c.post(path, json=dict(decision, trial_days=14)).status_code, 409
        )
        with self.sessions() as db:
            self.assertEqual(db.scalars(select(TrialRequest)).one().period_days, 21)

    def test_reject_when_plan_is_no_longer_available(self):
        self.login("applicant")
        self.c.post(self.app, json=self.data)
        self.login("owner")
        self.plan = None
        path = self.app + "/review"
        review = self.c.get(path).json()
        self.assertIsNone(review["trial_days"])
        review["status"] = "rejected"
        self.assertEqual(self.c.post(path, json=review).status_code, 422)
        review["reason"] = "Plan retired"
        self.assertEqual(self.c.post(path, json=review).status_code, 200)
        with self.sessions() as db:
            self.assertIsNone(db.scalar(select(TrialRequest)))

    def test_claim_is_scoped_and_requires_current_approval(self):
        from unittest.mock import Mock

        path = self.ticket()
        number = self.c.get(path).json()["ticket_number"]
        claim = self.root + "/ticket-assignment"
        lookup = claim + "?number=" + number
        for token in ("member", "other", "owner_only", "billing"):
            self.login(token)
            self.assertEqual(self.c.get(lookup).status_code, 403)
        self.login("other")
        self.assertEqual(
            self.c.get(lookup.replace(str(self.tenant), str(self.other))).status_code,
            404,
        )
        self.login("owner")
        review = self.c.get(lookup)
        self.assertEqual(review.status_code, 200)
        self.assertIn("no-store", review.headers["cache-control"])
        data = review.json()
        self.assertEqual(
            set(data),
            {
                "ticket_id",
                "tenant_id",
                "ticket_number",
                "staff_id",
                "revision",
                "messages",
                "priority",
            },
        )
        self.assertEqual(data["staff_id"], str(self.staff))
        for field, code in (("staff_id", 403), ("tenant_id", 403), ("ticket_id", 409)):
            self.assertEqual(
                self.c.post(claim, json=data | {field: str(uuid4())}).status_code, code
            )
        self.assertEqual(
            self.c.post(claim, json=data | {"revision": True}).status_code, 422
        )
        self.assertEqual(
            self.c.post(
                claim, json=data | {"assigned_to_user_id": str(self.staff)}
            ).status_code,
            422,
        )
        for denied in ("platform.owner", "customer.read"):
            self.c.app.state.access.licenses = Mock(
                permits=Mock(side_effect=lambda tenant, key: key != denied)
            )
            self.assertEqual(self.c.post(claim, json=data).status_code, 403)
        self.c.app.state.access.licenses = None
        for result in (False, 1, None):
            self.available_staff = Mock(return_value=result)
            self.assertEqual(self.c.post(claim, json=data).status_code, 409)
        self.available_staff = Mock(side_effect=OSError("private"))
        failure = self.c.post(claim, json=data)
        self.assertEqual(failure.status_code, 503)
        self.assertNotIn("private", failure.text)
        self.assertEqual(
            self.c.patch(
                path, json={"assigned_to_user_id": str(self.staff)}
            ).status_code,
            503,
        )
        self.assertIsNone(self.c.get(path).json()["assigned_to_user_id"])

    def test_claim_rejects_stale_reviews_and_duplicate_receipts(self):
        path = self.ticket()
        number = self.c.get(path).json()["ticket_number"]
        self.login("owner")
        claim = self.root + "/ticket-assignment"
        lookup = claim + "?number=" + number
        data = self.c.get(lookup).json()
        self.assertEqual(
            self.c.post(path + "/messages", json={"body": "New reply"}).status_code, 201
        )
        self.assertEqual(self.c.post(claim, json=data).status_code, 409)
        data = self.c.get(lookup).json()
        self.assertEqual(
            self.c.post(path + "/notes", json={"body": "Internal"}).status_code, 201
        )
        self.assertEqual(self.c.post(claim, json=data).status_code, 409)
        data = self.c.get(lookup).json()
        self.assertEqual(data["messages"], 2)
        for staff in (str(self.staff), None):
            self.assertEqual(
                self.c.patch(path, json={"assigned_to_user_id": staff}).status_code, 200
            )
        self.assertEqual(self.c.post(claim, json=data).status_code, 409)
        fresh = self.c.get(lookup).json()
        self.assertNotIn("Internal", str(fresh))
        receipt = self.c.post(claim, json=fresh)
        self.assertEqual(receipt.status_code, 200)
        self.assertTrue(receipt.json()["assigned"])
        self.assertEqual(self.c.post(claim, json=fresh).status_code, 409)
        self.assertEqual(self.c.get(lookup).status_code, 409)
        self.assertEqual(
            self.c.get(path).json()["assigned_to_user_id"], str(self.staff)
        )
        with self.sessions() as db:
            event = db.scalars(
                select(AuditLog).filter_by(action="support.ticket.claim")
            ).one()
            self.assertEqual(str(event.id), receipt.json()["audit_id"])
            self.assertEqual(event.actor_user_id, self.staff)
            self.assertEqual(event.tenant_id, self.tenant)
            self.assertEqual(event.resource_id, fresh["ticket_id"])


    def test_exact_claim_receipt_is_read_only_and_fails_closed(self):
        from unittest.mock import Mock

        path = self.ticket()
        number = self.c.get(path).json()["ticket_number"]
        self.login("owner")
        claim = self.root + "/ticket-assignment"
        receipt_path = claim + "/receipt?number=" + number
        self.assertEqual(self.c.get(receipt_path).status_code, 409)
        self.assertEqual(self.c.post(path + "/notes", json={"body": "Private fixture"}).status_code, 201)
        reviewed = self.c.get(claim + "?number=" + number).json()
        saved = self.c.post(claim, json=reviewed).json()
        self.assertEqual(saved["messages"], 1)
        self.available_staff = Mock(side_effect=OSError("Synthetic directory outage"))
        for token in ("member", "other", "owner_only", "billing"):
            self.login(token)
            self.assertEqual(self.c.get(receipt_path).status_code, 403)
        self.login("other")
        self.assertEqual(self.c.get(receipt_path.replace(str(self.tenant), str(self.other))).status_code, 404)
        self.login("alternate")
        self.assertEqual(self.c.get(receipt_path).status_code, 409)
        self.login("owner")
        for denied in ("platform.owner", "customer.read"):
            self.c.app.state.access.licenses = Mock(
                permits=Mock(side_effect=lambda tenant, key: key != denied)
            )
            self.assertEqual(self.c.get(receipt_path).status_code, 403)
        self.c.app.state.access.licenses = None
        for _ in range(2):
            recorded = self.c.get(receipt_path)
            self.assertEqual(recorded.status_code, 200)
            self.assertEqual(recorded.json(), saved)
            self.assertIn("no-store", recorded.headers["cache-control"])
            self.assertNotIn("Private fixture", recorded.text)
        self.available_staff.assert_not_called()
        with self.sessions() as db:
            self.assertEqual(len(db.scalars(select(AuditLog).filter_by(action="support.ticket.claim")).all()), 1)
        self.assertEqual(self.c.post(claim, json=reviewed).status_code, 409)
        self.assertEqual(self.c.post(path + "/messages", json={"body": "New fixture reply"}).status_code, 201)
        self.assertEqual(self.c.get(receipt_path).status_code, 409)

    def test_random_legacy_claim_event_cannot_be_presented_as_new_exact_receipt(self):
        path = self.ticket()
        number = self.c.get(path).json()["ticket_number"]
        self.login("owner")
        claim = self.root + "/ticket-assignment"
        reviewed = self.c.get(claim + "?number=" + number).json()
        saved = self.c.post(claim, json=reviewed).json()
        with self.sessions.begin() as db:
            event = db.scalars(select(AuditLog).filter_by(action="support.ticket.claim")).one()
            self.assertEqual(str(event.id), saved["audit_id"])
            event.id = uuid4()
        self.assertEqual(self.c.get(claim + "/receipt?number=" + number).status_code, 409)
        self.assertEqual(self.c.get(path).json()["assigned_to_user_id"], str(self.staff))

    def test_versioned_claim_event_is_bound_to_every_review_field(self):
        from ithute_customer_operations.api import Assignment, claim_event_id

        path = self.ticket()
        number = self.c.get(path).json()["ticket_number"]
        self.login("owner")
        claim = self.root + "/ticket-assignment"
        payload = self.c.get(claim + "?number=" + number).json()
        review = Assignment.model_validate(payload)
        event = claim_event_id(review)
        self.assertEqual(event.version, 5)
        self.assertEqual(event, claim_event_id(
            Assignment.model_validate(dict(reversed(list(payload.items()))))
        ))
        for key, replacement in (
            ("tenant_id", str(uuid4())), ("ticket_id", str(uuid4())),
            ("staff_id", str(uuid4())), ("ticket_number", "MD-20261231-11111111"),
            ("priority", "low"), ("revision", payload["revision"] + 1),
            ("messages", payload["messages"] + 1),
        ):
            self.assertNotEqual(event, claim_event_id(
                Assignment.model_validate(payload | {key: replacement})
            ))
        saved = self.c.post(claim, json=payload)
        self.assertEqual(saved.status_code, 200)
        self.assertEqual(saved.json()["audit_id"], str(event))

    def test_reviewed_support_request_is_private_exact_and_replayable(self):
        from ithute_customer_operations.storage import SupportTicket, SupportTicketMessage
        request = self.root + "/ticket-request"
        record = dict(request_id=str(uuid4()), subject=" Synthetic help ",
                      category=" SUPPORT ", description=" Review disposable workflow ",
                      priority="urgent")
        self.assertEqual(self.c.get(request + "/receipt", params={
            "request_id": record["request_id"]}).status_code, 404)
        self.login("owner_only")
        self.assertEqual(self.c.post(request, json=record).status_code, 403)
        self.login("member")
        for data in (dict(record, subject="x"), dict(record, description=" " * 10),
                     dict(record, request_id="bad"), dict(record, unexpected=True)):
            self.assertEqual(self.c.post(request, json=data).status_code, 422)
        reply = self.c.post(request, json=record)
        self.assertEqual(reply.status_code, 200)
        receipt = reply.json()
        self.assertEqual({k: receipt[k] for k in record}, dict(
            record, subject="Synthetic help", category="support",
            description="Review disposable workflow"))
        self.assertTrue(receipt["created"])
        self.assertEqual(self.c.post(request, json=record).json(), receipt)
        self.assertEqual(self.c.post(request, json=dict(record, priority="low")).status_code, 409)
        def read():
            return self.c.get(request + "/receipt", params={"request_id": record["request_id"]})
        self.assertEqual(read().json(), receipt)
        self.login("alternate")
        self.assertEqual(read().status_code, 404)
        self.login("other")
        self.assertEqual(read().status_code, 403)
        self.assertEqual(self.c.get(
            f"/api/v1/customer_operations/tenants/{self.other}/ticket-request/receipt",
            params={"request_id": record["request_id"]}).status_code, 404)
        self.login("owner")
        self.assertEqual(read().status_code, 404)
        # Existing operations can change priority, add internal notes and
        # resolve a ticket. The original requester receipt stays immutable.
        detail = self.root + "/tickets/" + receipt["ticket_id"]
        self.assertEqual(self.c.patch(detail, json={
            "priority": "low", "status": "resolved"}).status_code, 200)
        self.assertEqual(self.c.post(detail + "/notes", json={
            "body": "Synthetic internal note"}).status_code, 201)
        self.login("member")
        self.assertEqual(read().json(), receipt)
        self.assertEqual(self.c.post(request, json=record).json(), receipt)
        current = self.c.get(detail).json()
        self.assertEqual(current["priority"], "low")
        self.assertEqual(current["status"], "resolved")
        self.assertEqual(current["messages"], [])
        with self.sessions() as db:
            self.assertEqual(len(db.scalars(select(SupportTicket)).all()), 1)
            self.assertEqual(len(db.scalars(select(SupportTicketMessage)).all()), 1)
            self.assertEqual(len(db.scalars(select(Notification)).all()), 1)
            events = db.scalars(select(AuditLog).where(AuditLog.action == "support.ticket.create")).all()
            self.assertEqual(len(events), 1)
            self.assertEqual(str(events[0].id), receipt["audit_id"])
