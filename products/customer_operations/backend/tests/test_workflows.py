from unittest import TestCase
from uuid import uuid4
from time import time
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool
from ithute_shared import ProductSession
from ithute_customer_operations import create_app
from ithute_customer_operations.service import Customers, Plan, ProductReference
from ithute_customer_operations.storage import Base, Account, TrialRequest, AuditLog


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
        self.plan = Plan(self.tenant, "business", True, False)
        self.ref = ProductReference(self.tenant, "imail", uuid4())
        service = Customers(
            self.sessions,
            lambda *_: self.plan,
            lambda *_: self.ref,
            lambda t, u: t == self.tenant and u == self.staff,
        )

        async def verify(token):
            if token not in {
                "member",
                "owner",
                "other",
                "applicant",
                "self",
                "billing",
            }:
                return None
            tenant = self.other if token == "other" else self.tenant
            actor = self.staff if token in {"owner", "other"} else user
            rights = {"customer.read"}
            if token in ("owner", "other", "self"):
                rights.add("platform.owner")
            if token in ("self", "applicant"):
                rights.add("customer.apply")
            if token == "billing":
                rights.add("billing.manage")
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
