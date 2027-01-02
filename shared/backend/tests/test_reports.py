from time import time
from unittest import TestCase
from fastapi import FastAPI
from fastapi.testclient import TestClient
from ithute_shared import ProductSession, ProductAccess
from ithute_shared.reports import Summary, install


class ReportingTests(TestCase):
    def test_scoped_summary_and_export(self):
        async def verify(token):
            rights = {"billing.reports.read", "billing.read"}
            if token == "viewer":
                rights.remove("billing.read")
            return ProductSession(
                "billing", token, "one", frozenset(rights), int(time()) + 60
            )

        calls = []

        def report(grant):
            calls.append(grant.subject)
            if grant.subject == "offline":
                raise OSError("private provider detail")
            return Summary(
                grant.product,
                "two" if grant.subject == "wrong" else "one",
                grant.subject,
                {"=BAD": 1} if grant.subject == "bad" else {"open": 3, "closed": 4},
            )

        app = FastAPI()
        ProductAccess("billing", verify).install(app)
        install(app, "invoices", report, permissions=["billing.read"])
        base = "/api/v1/billing/tenants/one/reports/invoices"
        with TestClient(app) as client:

            def get(token, url=base):
                return client.get(url, headers={"Authorization": "Bearer " + token})

            self.assertEqual(get("viewer", base + ".csv").status_code, 403)
            self.assertEqual(
                get("reader", base.replace("/one/", "/two/")).status_code, 403
            )
            self.assertEqual(calls, [])
            self.assertEqual(get("reader").json()["metrics"]["open"], 3)
            export = get("reader", base + ".csv")
            self.assertEqual(export.text, "metric,value\r\nclosed,4\r\nopen,3\r\n")
            self.assertIn("no-store", export.headers["cache-control"])
            for token in ["bad", "wrong", "offline"]:
                result = get(token, base + ".csv")
                self.assertEqual(result.status_code, 503)
                self.assertNotIn("private provider detail", result.text)
