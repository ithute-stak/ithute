"""Small standalone HTTP integration; PostgreSQL recovery/race is a separate gate."""
from time import time
from uuid import uuid4
import unittest

from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from ithute_billing import create_app
from ithute_billing.catalog import DEFAULT_PLANS
from ithute_billing.models import Base, BillingPlan, TenantSubscription
from ithute_billing.trial_enrollment import history, metadata
from ithute_billing.trial_policy import TrialOffers
from ithute_billing.usage import Usage
from ithute_shared import ProductSession


class LocalTrialApi(unittest.TestCase):
    def setUp(self):
        self.tenant, self.other = uuid4(), uuid4()
        self.engine = create_engine("sqlite://", poolclass=StaticPool,
            connect_args={"check_same_thread": False},
            execution_options={"schema_translate_map":{"billing": None}})
        self.addCleanup(self.engine.dispose)
        Base.metadata.create_all(self.engine)
        metadata.create_all(self.engine)
        self.sessions = sessionmaker(self.engine)
        with self.sessions() as db:
            data = dict(DEFAULT_PLANS[0], code="local-eval", name="Local evaluation",
                monthly_price_minor=0, annual_price_minor=None, setup_fee_minor=0,
                minimum_term_months=0, price_from=False, allow_metered_overages=False,
                overage_mailbox_minor=0, overage_domain_minor=0, overage_storage_gb_minor=0,
                overage_api_key_minor=0, overage_hosted_project_minor=0,
                overage_hosting_storage_gb_minor=0, overage_database_minor=0,
                overage_database_storage_gb_minor=0, overage_source_storage_gb_minor=0,
                included_mailboxes=4, included_domains=2, customer_visible=True,
                lifecycle_state="sellable", is_active=True)
            plan = BillingPlan(**data)
            db.add(plan); db.commit()
            self.plan = plan.id
        self.offline = False
        self.calls = 0
        def meter(tenant):
            self.calls += 1
            if self.offline:
                raise TimeoutError("Synthetic meter unavailable")
            return Usage(tenant, 0, 0, 0, 0, 0, 0, 0, 0, 0)
        async def verify(token):
            scope, product = self.tenant, "billing"
            grants = ["billing.read", "billing.manage"]
            if token == "foreign":
                scope = self.other
            elif token == "wrong-product":
                product = "hardware"
            elif token == "reader":
                grants = ["billing.read"]
            elif token != "synthetic-manager":
                return None
            return ProductSession(product, token, str(scope), frozenset(grants), int(time())+600)
        self.verify = verify
        self.app = create_app(verify=verify, sessions=self.sessions, meter=meter,
                              trial_offers=TrialOffers({self.tenant:{self.plan:14}}))
        self.client = TestClient(self.app)
        self.addCleanup(self.client.close)
        self.scope = f"/api/v1/billing/tenants/{self.tenant}/trial-enrollment"
        self.headers = {"Authorization":"Bearer synthetic-manager"}
        self.query = {"operation":"start", "plan_id":str(self.plan)}

    def test_review_start_entitlement_cancel_and_historical_replay(self):
        initial = self.client.get(self.scope, headers=self.headers)
        self.assertEqual(initial.status_code,200)
        self.assertEqual(initial.json()["state"],"eligible")
        check = self.client.get(self.scope+"/preview", headers=self.headers, params=self.query).json()
        self.assertEqual(check["limits"]["mailboxes"],4)
        payload = {**self.query,"review":check["review"]}
        response = self.client.post(self.scope, headers=self.headers, json=payload)
        self.assertEqual(response.status_code,200, response.text)
        first = response.json()
        self.assertEqual(self.client.post(self.scope, headers=self.headers,json=payload).json(),first)
        entitlement = f"/api/v1/billing/tenants/{self.tenant}/entitlements/mailbox"
        self.assertIs(self.client.get(entitlement,headers=self.headers).json()["allowed"],True)
        self.offline = True
        count = self.calls
        cancel = self.client.get(self.scope+"/preview",headers=self.headers,params={"operation":"cancel"}).json()
        self.assertEqual(cancel["prior"],first["receipt_digest"])
        changed = self.client.post(self.scope,headers=self.headers,
            json={"operation":"cancel","review":cancel["review"]})
        self.assertEqual(changed.status_code,200,changed.text)
        self.assertEqual(changed.json()["subscription_id"], first["subscription_id"])
        self.assertEqual(self.client.get(self.scope+"/receipt",headers=self.headers,
            params={"operation":"start","review_id":first["review"]}).json(),first)
        self.assertEqual(self.calls,count)
        self.offline=False
        self.assertIs(self.client.get(entitlement,headers=self.headers).json()["allowed"],False)
        self.assertEqual(self.client.get(self.scope+"/preview",headers=self.headers,params=self.query).status_code,409)
        with self.sessions() as db:
            self.assertEqual(len(db.scalars(select(TenantSubscription)).all()),1)
            self.assertEqual(len(db.execute(select(history)).all()),2)

    def test_denied_and_meter_unavailable_leave_empty_store(self):
        for token, status in (("foreign",403),("wrong-product",401),("reader",403),("unknown",401)):
            result=self.client.get(self.scope,headers={"Authorization":"Bearer "+token})
            self.assertEqual(result.status_code,status)
        self.offline=True
        self.assertEqual(self.client.get(self.scope+"/preview",headers=self.headers,params=self.query).status_code,503)
        with self.sessions() as db:
            self.assertFalse(db.execute(select(history)).all())
            self.assertFalse(db.scalars(select(TenantSubscription)).all())

    def test_explicit_absent_meter_history_and_local_cancellation(self):
        policy = TrialOffers({self.tenant: {self.plan:14}})
        for kwargs in ({"sessions": self.sessions}, {"local_only": True},
                       {"sessions": self.sessions, "local_only": True, "meter": lambda _: None},
                       {"sessions": self.sessions, "local_only": 1}):
            with self.assertRaises(ValueError):
                create_app(**kwargs)
        connected = self.client
        review = connected.get(self.scope+"/preview", headers=self.headers, params=self.query)
        self.assertEqual(review.status_code, 200)
        started = connected.post(self.scope, headers=self.headers,
            json={**self.query, "review": review.json()["review"]})
        self.assertEqual(started.status_code, 200)
        count = self.calls
        with TestClient(create_app(verify=self.verify, sessions=self.sessions,
                                  trial_offers=policy, local_only=True)) as offline:
            reply = offline.get(self.scope+"/receipt", headers=self.headers,
                params={"operation":"start", "review_id":started.json()["review"]})
            self.assertEqual(reply.json(), started.json())
            prefix = self.scope.rsplit("/", 1)[0]
            for endpoint in ("summary", "entitlements/mailbox", "plan-comparison"):
                reply = offline.get(prefix+"/"+endpoint, headers=self.headers)
                self.assertEqual(reply.status_code, 503)
                self.assertEqual(reply.headers["cache-control"], "private, no-store")
            for endpoint in ("invoices", "payments"):
                self.assertEqual(offline.get(prefix+"/"+endpoint, headers=self.headers).json(), {"items":[]})
            for token, status in (("foreign",403),("wrong-product",401),("reader",403),("unknown",401)):
                self.assertEqual(offline.get(self.scope, headers={"Authorization":"Bearer "+token}).status_code,status)
            cancel = offline.get(self.scope+"/preview", headers=self.headers, params={"operation":"cancel"})
            self.assertEqual(cancel.status_code, 200)
            intent = {"operation":"cancel", "review":cancel.json()["review"]}
            canceled = offline.post(self.scope, headers=self.headers, json=intent)
            self.assertEqual(canceled.status_code, 200)
            self.assertEqual(offline.post(self.scope, headers=self.headers, json=intent).json(), canceled.json())
        self.assertEqual(self.calls, count)
        self.assertEqual(connected.post(self.scope, headers=self.headers, json=intent).json(), canceled.json())
        with self.sessions() as db:
            self.assertEqual(len(db.execute(select(history)).all()), 2)
            self.assertEqual(len(db.scalars(select(TenantSubscription)).all()), 1)

    def test_explicit_factory_and_no_paid_plan_eligibility(self):
        with self.assertRaises(ValueError):
            create_app(trial_offers=TrialOffers({self.tenant:{self.plan:14}}))
        with self.assertRaises(ValueError):
            create_app(sessions=self.sessions,meter=lambda _:None,trial_offers=True)
        with self.sessions() as db:
            db.get(BillingPlan,self.plan).monthly_price_minor=1
            db.commit()
        self.assertEqual(self.client.get(self.scope,headers=self.headers).json()["options"],[])
        self.assertEqual(self.client.get(self.scope+"/preview",headers=self.headers,params=self.query).status_code,409)
