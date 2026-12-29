from unittest import TestCase
from uuid import uuid4, UUID
from time import time
from types import SimpleNamespace
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool
from ithute_shared import ProductSession
from ithute_domains import create_app
from ithute_domains.storage import Base, Account, Domain, DomainVerificationAttempt
from ithute_domains.ownership import check_ownership, token_hash
from ithute_domains.service import Domains, Package, Certificate


class Workflow(TestCase):
    def setUp(self):
        engine = create_engine(
            "sqlite://",
            connect_args={"check_same_thread": False},
            poolclass=StaticPool,
            execution_options={"schema_translate_map": {"domains": None}},
        )
        Base.metadata.create_all(engine)
        self.sessions = sessionmaker(engine)
        self.first, self.second, user = uuid4(), uuid4(), uuid4()
        with self.sessions.begin() as db:
            db.add_all([Account(tenant_id=t) for t in (self.first, self.second)])

        async def verify(token):
            rights = {"dns.read"}
            if token in ("owner", "other"):
                rights.add("dns.manage")
            return ProductSession(
                "domains",
                str(user),
                str(self.second if token == "other" else self.first),
                frozenset(rights),
                int(time()) + 120,
            )

        self.txt = {}
        self.plan = Package(self.first, True, 1, 2)
        self.cert = None
        service = Domains(
            self.sessions,
            lambda t: self.plan,
            lambda n: self.txt.get(n, []),
            "mail.example.invalid",
            certificate=lambda *_: self.cert,
        )
        self.client = self.enterContext(
            TestClient(create_app(service=service, verify=verify))
        )
        self.client.headers["Authorization"] = "Bearer owner"
        self.prefix = f"/api/v1/domains/tenants/{self.first}"
        self.claims = self.prefix + "/claims"

    def create(self, mode="platform"):
        result = self.client.post(
            self.claims, json={"name": "Example.Invalid.", "dns_mode": mode}
        )
        self.assertEqual(result.status_code, 201, result.text)
        self.data = result.json()
        self.url = self.claims + "/" + self.data["id"]
        self.txt[self.data["verification_record_name"]] = [
            self.data["verification_value"]
        ]

    def verified(self, mode="platform"):
        self.create(mode)
        self.assertTrue(self.client.post(self.url + "/verify").json()["verified"])

    def test_challenge(self):
        self.create()
        token = self.data["verification_value"]
        self.assertNotIn(token, self.client.get(self.url).text)
        values = self.txt[self.data["verification_record_name"]]
        values[0] = token + "bad"
        self.assertFalse(
            self.client.post(self.url + "/verify", json={"token": token}).json()[
                "verified"
            ]
        )
        self.assertEqual(self.client.get(self.url + "/zone").status_code, 409)
        values[0] = token
        self.assertTrue(self.client.post(self.url + "/verify").json()["verified"])
        self.assertEqual(self.client.post(self.url + "/verify").status_code, 409)
        with self.sessions() as db:
            row = db.scalar(select(Domain))
            self.assertNotEqual(
                row.verification_token_hash, token_hash(token.split("=", 1)[1])
            )
            self.assertEqual(
                [
                    a.observed_values_json
                    for a in db.scalars(select(DomainVerificationAttempt))
                ],
                ["[]", "[]"],
            )

    def test_isolation(self):
        self.verified()
        self.client.headers["Authorization"] = "Bearer reader"
        self.assertEqual(
            self.client.post(self.url + "/renewal-review").status_code, 403
        )
        self.client.headers["Authorization"] = "Bearer other"
        self.assertEqual(self.client.get(self.url).status_code, 403)
        other = self.url.replace(str(self.first), str(self.second))
        for suffix in ("", "/zone", "/certificate", "/mail-preview"):
            self.assertEqual(self.client.get(other + suffix).status_code, 404)

    def test_limits(self):
        self.create()
        for plan in [
            self.plan,
            None,
            Package(self.first, False, 2, 2),
            Package(self.second, True, 3, 3),
        ]:
            self.plan = plan
            self.assertEqual(
                self.client.post(
                    self.claims, json={"name": "second.invalid"}
                ).status_code,
                402,
            )

    def test_external(self):
        self.verified("external")
        self.assertEqual(self.client.get(self.url + "/zone").status_code, 409)

    def test_delegation_policy(self):
        row = SimpleNamespace(
            ascii_name="example.invalid",
            dns_mode="platform",
            verification_method="nameserver",
        )
        ns = ["a.invalid", "b.invalid"]
        for actual, result in [(ns[:1], False), (ns, True)]:
            self.assertEqual(
                check_ownership(row, None, None, lambda n: actual, ns)[0], result
            )
        row.dns_mode = "external"
        self.assertFalse(check_ownership(row, None, None, lambda n: ns, ns)[0])

    def test_mail_preview_and_versions(self):
        self.verified()
        zone = self.url + "/zone"

        def edit(n, t, v, r):
            return self.client.put(
                zone,
                json=dict(name=n, type=t, contents=[v], expected_revision=r, ttl=600),
            ).status_code

        self.assertEqual(edit("www", "A", "192.0.2.1", 0), 200)
        self.assertEqual(edit("www", "A", "192.0.2.2", 0), 409)
        self.assertEqual(edit("www", "CNAME", "app.invalid.", 1), 409)
        self.assertEqual(edit("foreign.invalid.", "A", "192.0.2.3", 1), 422)
        self.assertEqual(edit("@", "TXT", "other-proof", 1), 200)
        before = self.client.get(zone).json()
        preview = self.client.get(self.url + "/mail-preview").json()
        spf = next(r for r in preview["generated"] if r["purpose"] == "spf")
        self.assertIn("other-proof", spf["values"][0])
        self.assertEqual(before, self.client.get(zone).json())
        self.assertEqual(edit("@", "TXT", "v=spf1 -all", 2), 200)
        self.assertIn(
            "existing_spf",
            [
                r["reason"]
                for r in self.client.get(self.url + "/mail-preview").json()["skipped"]
            ],
        )

    def test_orders_and_certificates(self):
        self.verified()
        order = self.prefix + "/orders"
        payload = dict(domain_name="example.invalid", operation="renew")
        result = self.client.post(order, json=payload).json()
        self.assertEqual(result["status"], "pending")
        self.assertFalse(result["response"]["registrar_automation"])
        self.assertEqual(self.client.post(order, json=payload).status_code, 409)
        for _ in range(2):
            self.assertFalse(
                self.client.post(self.url + "/renewal-review").json()["issued"]
            )
        for tenant in [self.second, self.first]:
            self.cert = Certificate(
                tenant,
                UUID(self.data["id"]),
                "example.invalid",
                {"notAfter": "Jan  3 00:00:00 2030 GMT"},
            )
            result = self.client.get(self.url + "/certificate")
            if tenant == self.second:
                self.assertEqual(result.status_code, 502)
            else:
                self.assertTrue(result.json()["review_pending"])
                self.assertIn("2030", result.json()["expires_at"])
