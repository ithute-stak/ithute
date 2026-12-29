from time import time
from unittest import TestCase
from unittest.mock import patch

from fastapi import Depends, FastAPI
from fastapi.testclient import TestClient
from ithute_shared import ProductSession, ProductAccess
from ithute_shared.licensing import ProductLicenses, Subscription


class LicensingTests(TestCase):
    def test_boundaries(self):
        for state, grace, expected in [
            ("active", None, [True, False, False]),
            ("trialing", None, [True, False, False]),
            ("past_due", None, [False, False, False]),
            ("past_due", 25, [True, True, False]),
            ("canceled", None, [False, False, False]),
        ]:
            item = Subscription("tenant", "basic", state, 10, 20, grace)
            self.assertFalse(item.valid(9))
            self.assertEqual([item.valid(i) for i in (10, 20, 25)], expected)

    def test_projection_is_local_and_copied(self):
        plans = {
            "office_only": {"office": ["edit"]},
            "suite": {"office": ["files"], "imail": ["messages"]},
        }
        records = [Subscription("a", plan, "active", 10, 20) for plan in plans]
        records.append(Subscription("b", "office_only", "trialing", 10, 16))
        office = ProductLicenses("office", plans, records)
        mail = ProductLicenses("imail", plans, records)
        plans["suite"]["office"].append("untrusted")
        with patch("ithute_shared.licensing.time", return_value=15):
            self.assertEqual(office.features("a"), {"edit", "files"})
            self.assertEqual(office.features("b"), {"edit"})
            self.assertEqual(mail.features("a"), {"messages"})
            self.assertFalse(mail.features("b"))
        with patch("ithute_shared.licensing.time", return_value=20):
            self.assertFalse(office.features("a"))

    def test_invalid_inputs(self):
        with self.assertRaises(ValueError):
            Subscription("a", "basic", "active", 5, 4)
        with self.assertRaises(ValueError):
            ProductLicenses("office", {"suite": {"office": "edit"}}, [])
        with self.assertRaises(ValueError):
            ProductLicenses(
                "office", {}, [Subscription("a", "missing", "active", 1, 2)]
            )

    def test_enforcement_preserves_authorization(self):
        async def verify(token):
            permissions = frozenset({"read"}) if token == "reader" else frozenset()
            return ProductSession(
                "billing", "user", "a", permissions, int(time()) + 500
            )

        app = FastAPI()
        access = ProductAccess("billing", verify)
        access.install(app)

        @app.get("/tenants/{tenant_id}/reports")
        def reports(grant=Depends(access.require("read"))):
            return {"tenant": grant.tenant}

        records = [Subscription("a", "basic", "active", 1, 20)]
        policy = ProductLicenses(
            "billing",
            {"basic": {"billing": ["reports"]}},
            records,
            required={"read": "reports"},
        )
        with self.assertRaises(ValueError):
            ProductLicenses("office", {}, []).install(app)
        policy.install(app)
        with self.assertRaises(ValueError):
            policy.install(app)
        with TestClient(app) as client, patch(
            "ithute_shared.licensing.time", return_value=10
        ) as now:
            headers = {"Authorization": "Bearer reader"}
            url = "/api/v1/billing/tenants/a/license"
            self.assertEqual(
                client.get(url, headers=headers).json()["features"], ["reports"]
            )
            self.assertEqual(
                client.get(url.replace("/a/", "/b/"), headers=headers).status_code, 403
            )
            self.assertEqual(
                client.get(
                    "/tenants/a/reports", headers={"Authorization": "Bearer visitor"}
                ).status_code,
                403,
            )
            self.assertEqual(
                client.get("/tenants/a/reports", headers=headers).status_code, 200
            )
            now.return_value = 20
            self.assertEqual(
                client.get("/tenants/a/reports", headers=headers).status_code, 403
            )
            self.assertEqual(
                client.get("/api/v1/billing/session", headers=headers).status_code, 200
            )
