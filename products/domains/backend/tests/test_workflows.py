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
from ithute_domains.storage import Base, Account, Domain, DomainVerificationAttempt, DomainOrder, Audit, RenewalReview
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

        observer = uuid4()

        async def verify(token):
            rights = {"dns.read"}
            if token in ("owner", "other", "observer"):
                rights.add("dns.manage")
            if token == "manage-only":
                rights = {"dns.manage"}
            return ProductSession(
                "domains",
                str(observer if token == "observer" else user),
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

    def test_address_insert_requires_evidence_read_manage_and_active_plan(self):
        self.create()
        path = self.prefix + "/draft-address"
        query = dict(domain="example.invalid", name="www.example.invalid")
        change = dict(
            **query,
            domain_id=self.data["id"],
            revision=0,
            addresses=["192.0.2.10", "192.0.2.11"],
            ttl=300,
        )
        self.assertEqual(self.client.get(path, params=query).status_code, 409)
        self.assertEqual(self.client.post(path, json=change).status_code, 409)
        self.assertTrue(self.client.post(self.url + "/verify").json()["verified"])
        for token in ("reader", "manage-only", "other"):
            headers = {"Authorization": "Bearer " + token}
            self.assertEqual(
                self.client.post(path, json=change, headers=headers).status_code, 403
            )
        foreign = path.replace(str(self.first), str(self.second))
        for reply in (
            self.client.get(
                foreign, params=query, headers={"Authorization": "Bearer other"}
            ),
            self.client.post(
                foreign, json=change, headers={"Authorization": "Bearer other"}
            ),
        ):
            self.assertEqual(reply.status_code, 404)
        for bad in (
            dict(name="elsewhere.invalid"),
            dict(name="www.notexample.invalid"),
            dict(name="www"),
            dict(name="WWW.example.invalid"),
            dict(addresses=[]),
            dict(addresses=["192.0.2.1"] * 2),
            dict(addresses=["::1"]),
            dict(addresses=["192.00.2.1"]),
            dict(addresses=["192.0.2.1/24"]),
            dict(addresses=[f"192.0.2.{i}" for i in range(9)]),
            dict(ttl=59),
            dict(ttl=True),
            dict(revision=0.0),
            dict(published=True),
        ):
            self.assertEqual(
                self.client.post(path, json={**change, **bad}).status_code, 422, bad
            )
        for bad in (dict(revision=1), dict(domain_id=str(uuid4()))):
            self.assertEqual(
                self.client.post(path, json={**change, **bad}).status_code, 409
            )
        self.plan = Package(self.second, True, 1, 2)
        self.assertEqual(self.client.post(path, json=change).status_code, 402)
        self.assertEqual(self.client.get(self.url + "/zone").json()["revision"], 0)
        self.plan = Package(self.first, True, 1, 2)
        before = self.client.get(path, params=query)
        self.assertIn("no-store", before.headers["cache-control"])
        self.assertEqual(
            before.json(),
            {
                **change,
                "tenant_id": str(self.first),
                "addresses": [],
                "ttl": None,
                "published": False,
            },
        )
        saved = self.client.post(path, json=change)
        self.assertEqual(
            saved.json(),
            {**change, "tenant_id": str(self.first), "revision": 1, "published": False},
        )
        for revision in (0, 1):
            replacement = {**change, "revision": revision, "addresses": ["192.0.2.13"]}
            self.assertEqual(self.client.post(path, json=replacement).status_code, 409)
        self.assertEqual(self.client.get(path, params=query).json(), saved.json())

    def test_draft_address_never_returns_other_records_or_edits_aliases(self):
        self.verified()
        path = self.prefix + "/draft-address"
        query = dict(domain="example.invalid", name="mail.example.invalid")
        for revision, (kind, value) in enumerate(
            (("CNAME", "alias"), ("TXT", "private-value"))
        ):
            payload = dict(
                name="mail" if kind == "CNAME" else "@",
                type=kind,
                contents=[value],
                ttl=600,
                expected_revision=revision,
            )
            self.assertEqual(
                self.client.put(self.url + "/zone", json=payload).status_code, 200
            )
        self.assertEqual(self.client.get(path, params=query).status_code, 409)
        change = dict(
            **query,
            domain_id=self.data["id"],
            revision=2,
            addresses=["192.0.2.10"],
            ttl=300,
        )
        self.assertEqual(self.client.post(path, json=change).status_code, 409)
        change["name"] = query["name"] = query["domain"]
        self.assertNotIn("private-value", self.client.get(path, params=query).text)
        reply = self.client.post(path, json=change)
        self.assertEqual(reply.status_code, 200)
        self.assertNotIn("private-value", reply.text)
        self.assertIn("private-value", self.client.get(self.url + "/zone").text)
        with self.sessions.begin() as db:
            db.get(Domain, UUID(self.data["id"])).ownership_verified_at = None
        self.assertEqual(self.client.get(path, params=query).status_code, 409)
        change.update(name="new.example.invalid", revision=3)
        self.assertEqual(self.client.post(path, json=change).status_code, 409)

    def test_address_failure_rolls_back_and_damaged_sets_require_reconciliation(self):
        from unittest.mock import patch
        from ithute_domains.storage import Record

        self.verified()
        path = self.prefix + "/draft-address"
        query = dict(domain="example.invalid", name="www.example.invalid")
        change = dict(
            **query,
            domain_id=self.data["id"],
            revision=0,
            addresses=["192.0.2.10"],
            ttl=300,
        )

        def fail(db, *_):
            db.flush()
            raise RuntimeError("simulated audit failure")

        with patch("ithute_domains.addresses.audit", side_effect=fail):
            with self.assertRaisesRegex(RuntimeError, "simulated audit failure"):
                self.client.post(path, json=change)
        self.assertEqual(
            self.client.get(self.url + "/zone").json(),
            dict(revision=0, published=False, rrsets=[]),
        )
        self.assertEqual(self.client.post(path, json=change).status_code, 200)
        for invalid in (["private-value"], ["192.0.2.1"] * 2, [True], []):
            with self.sessions.begin() as db:
                db.get(Record, (UUID(self.data["id"]), query["name"], "A")).contents = (
                    invalid
                )
            reply = self.client.get(path, params=query)
            self.assertEqual(reply.status_code, 409)
            self.assertNotIn("private-value", reply.text)
            change["revision"] = 1
            self.assertEqual(self.client.post(path, json=change).status_code, 409)

    def test_ttl_editor_keeps_record_values_private_and_requires_current_revision(self):
        self.verified()
        path = self.prefix + "/draft-ttl"
        response = self.client.put(
            self.url + "/zone",
            json=dict(
                name="sample",
                type="TXT",
                contents=["private-fixture"],
                ttl=600,
                expected_revision=0,
            ),
        )
        self.assertEqual(response.status_code, 200, response.text)
        before = response.json()
        listed = self.client.get(path)
        self.assertEqual(listed.status_code, 200)
        self.assertIn("no-store", listed.headers["cache-control"])
        self.assertNotIn("private-fixture", listed.text)
        old = dict(
            domain_id=self.data["id"],
            domain="example.invalid",
            name="sample.example.invalid",
            type="TXT",
            ttl=600,
            revision=1,
        )
        self.assertEqual(listed.json(), {"items": [old], "more": False})
        keys = {key: old[key] for key in ("domain_id", "name", "type")}
        status = self.client.get(path + "/status", params=keys)
        self.assertEqual(status.json(), dict(old, published=False))
        self.assertNotIn("private-fixture", status.text)
        change = dict(old, previous=600, ttl=900)
        for token in ("reader", "manage-only", "other"):
            headers = {"Authorization": "Bearer " + token}
            self.assertEqual(
                self.client.post(path, json=change, headers=headers).status_code, 403
            )
        other_path = path.replace(str(self.first), str(self.second))
        headers = {"Authorization": "Bearer other"}
        self.assertEqual(
            self.client.get(other_path, headers=headers).json(),
            {"items": [], "more": False},
        )
        self.assertEqual(
            self.client.post(other_path, json=change, headers=headers).status_code, 404
        )
        for fields, status in (
            (dict(ttl=59), 422),
            (dict(ttl=86401), 422),
            (dict(ttl="900"), 422),
            (dict(revision=True), 422),
            (dict(contents=["test"]), 422),
            (dict(domain="different.invalid"), 409),
            (dict(previous=601), 409),
            (dict(name="absent.example.invalid"), 409),
            (dict(type="A"), 409),
            (dict(revision=0), 409),
            (dict(ttl=600), 422),
        ):
            result = self.client.post(path, json={**change, **fields})
            self.assertEqual(result.status_code, status, result.text)
        plan = self.plan
        for self.plan in (
            None,
            Package(self.second, True, 1, 1),
            Package(self.first, False, 1, 1),
        ):
            self.assertEqual(self.client.post(path, json=change).status_code, 402)
        self.plan = plan
        self.assertEqual(self.client.get(self.url + "/zone").json(), before)
        saved = self.client.post(path, json=change)
        self.assertEqual(saved.json(), dict(change, revision=2, published=False))
        self.assertEqual(self.client.post(path, json=change).status_code, 409)
        before["revision"] = 2
        before["rrsets"][0]["ttl"] = 900
        self.assertEqual(self.client.get(self.url + "/zone").json(), before)

    def test_ttl_pages_and_bad_package_data(self):
        self.verified()
        path = self.prefix + "/draft-ttl"
        for index in range(26):
            result = self.client.put(
                self.url + "/zone",
                json=dict(
                    name=f"host{index:02d}",
                    type="A",
                    contents=["192.0.2.1"],
                    ttl=60,
                    expected_revision=index,
                ),
            )
            self.assertEqual(result.status_code, 200)
        first = self.client.get(path).json()
        last = self.client.get(path + "?offset=25").json()
        self.assertTrue(first["more"])
        self.assertFalse(last["more"])
        self.assertEqual(len(first["items"]), 25)
        self.assertEqual(len(last["items"]), 1)
        self.assertEqual(
            [r["name"] for r in first["items"] + last["items"]],
            [f"host{i:02d}.example.invalid" for i in range(26)],
        )
        self.assertEqual(self.client.get(path + "?offset=-1").status_code, 422)
        latest = last["items"][0]
        keys = {key: latest[key] for key in ("domain_id", "name", "type")}
        status = self.client.get(path + "/status", params=keys)
        self.assertEqual(status.json(), dict(latest, published=False))
        self.assertIn("no-store", status.headers["cache-control"])
        for key, value, code in (
            ("domain_id", str(uuid4()), 404),
            ("name", "absent.example.invalid", 404),
            ("type", "TXT", 404),
            ("type", "not-a-type", 422),
        ):
            self.assertEqual(
                self.client.get(path + "/status", params={**keys, key: value}).status_code,
                code,
            )
        for token, code in (("reader", 200), ("manage-only", 403), ("other", 403)):
            self.assertEqual(
                self.client.get(path + "/status", params=keys,
                                headers={"Authorization": "Bearer " + token}).status_code,
                code,
            )
        foreign = path.replace(str(self.first), str(self.second)) + "/status"
        self.assertEqual(
            self.client.get(foreign, params=keys,
                            headers={"Authorization": "Bearer other"}).status_code, 404
        )
        change = dict(latest, previous=60, ttl=86400)
        plan = self.plan
        for invalid in (True, "1", 1.5, None):
            self.plan = Package(self.first, True, invalid, 1)
            self.assertEqual(self.client.post(path, json=change).status_code, 503)
        self.plan = plan
        self.assertEqual(self.client.post(path, json=change).json()["revision"], 27)
        # The exact comparison remains available when the plan is unavailable.
        self.plan = None
        result = self.client.get(path + "/status", params=keys)
        self.assertEqual(result.json(), {**latest, "ttl": 86400, "revision": 27, "published": False})
        self.assertEqual(self.client.get(path + "/status", params=keys).json(), result.json())

    def test_ttl_requires_verified_platform_claim(self):
        self.create()
        path = self.prefix + "/draft-ttl"
        change = dict(
            domain_id=self.data["id"],
            domain="example.invalid",
            name="sample.example.invalid",
            type="TXT",
            previous=600,
            ttl=900,
            revision=0,
        )
        self.assertEqual(self.client.get(path).json(), {"items": [], "more": False})
        self.assertEqual(self.client.post(path, json=change).status_code, 409)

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

    def test_order_review_is_scoped_bounded_and_does_not_infer_ownership(self):
        from datetime import datetime, timezone
        from ithute_domains.storage import DomainOrder

        path = self.prefix + "/order-review"
        params = {"name": "example.invalid"}
        self.assertEqual(self.client.get(path, params=params).json(), {
            "tenant_id": str(self.first), "name": params["name"],
            "items": [], "total": 0, "claim": None, "draft": None,
        })
        for invalid in ("../bad", "example.invalid.", "Example.invalid", "bad..invalid"):
            self.assertEqual(self.client.get(path, params={"name": invalid}).status_code, 422)
        for token in ("manage-only", "other"):
            self.assertEqual(self.client.get(
                path, params=params, headers={"Authorization": "Bearer " + token}
            ).status_code, 403)
        stamp = datetime(2026, 1, 1, tzinfo=timezone.utc)
        with self.sessions.begin() as db:
            for number in range(1, 13):
                db.add(DomainOrder(
                    id=UUID(int=number), tenant_id=self.second if number == 12 else self.first,
                    domain_name="other.invalid" if number == 11 else params["name"],
                    operation="register", years=1, provider="private",
                    provider_order_id="private_ref", response_json="private-data",
                    status="completed", created_by_user_id=uuid4(), created_at=stamp,
                ))
        result = self.client.get(path, params=params, headers={"Authorization": "Bearer viewer"})
        self.assertEqual(result.status_code, 200)
        self.assertIn("no-store", result.headers["cache-control"])
        self.assertNotIn("private", result.text)
        data = result.json()
        self.assertIsNone(data["claim"])
        self.assertIsNone(data["draft"])
        self.assertEqual(data["total"], 10)
        self.assertEqual(data["items"], [
            dict(id=str(UUID(int=n)), operation="register", status="completed",
                 years=1, created="2026-01-01")
            for n in range(10, 2, -1)
        ])
        self.assertEqual(self.client.get(path, params=params).json(), data)
        # Invalid history outside the first eight must also block a partial summary.
        with self.sessions.begin() as db:
            db.get(DomainOrder, UUID(int=1)).status = "private"
        bad = self.client.get(path, params=params)
        self.assertEqual(bad.status_code, 409)
        self.assertNotIn("private", bad.text)

    def test_external_and_suspended_claims_hide_draft_metadata(self):
        from ithute_domains.storage import DomainStatus

        self.verified("external")
        path = self.prefix + "/order-review"
        query = {"name": "example.invalid"}
        current = self.client.get(path, params=query).json()
        self.assertEqual(current["claim"]["status"], "verified")
        self.assertEqual(current["claim"]["dns_mode"], "external")
        self.assertIsNone(current["draft"])
        for state in (DomainStatus.suspended, DomainStatus.archived):
            with self.sessions.begin() as db:
                db.get(Domain, UUID(self.data["id"])).status = state
            observed = self.client.get(path, params=query).json()
            self.assertEqual(observed["claim"]["status"], state.value)
            self.assertIsNone(observed["draft"])

    def test_claim_review_never_returns_challenges_or_zone_contents(self):
        self.verified()
        path = self.prefix + "/order-review"
        query = {"name": "example.invalid"}
        seeded = self.client.put(self.url + "/zone", json={
            "expected_revision": 0, "name": "sample", "type": "TXT",
            "ttl": 300, "contents": ["private-marker"],
        })
        self.assertEqual(seeded.status_code, 200)
        observed = self.client.get(path, params=query)
        self.assertEqual(observed.status_code, 200)
        self.assertNotIn("private-marker", observed.text)
        self.assertNotIn(self.data["verification_value"], observed.text)
        info = observed.json()
        self.assertEqual(info["items"], [])
        self.assertEqual(info["claim"], dict(status="verified", dns_mode="platform", revision=1))
        self.assertEqual(info["draft"], dict(revision=1, published=False, count=1))
        with self.sessions.begin() as db:
            db.get(Domain, UUID(self.data["id"])).ownership_verified_at = None
        self.assertEqual(self.client.get(path, params=query).status_code, 409)

    def test_reviewed_order_receipt_exact_replay_and_scope(self):
        path = self.prefix + "/order-requests"
        receipt_path = path + "/receipt"
        intent = {"order_id": str(uuid4()), "domain_name": "reviewed.invalid",
                  "operation": "register", "years": 2}
        def count():
            with self.sessions() as db:
                return len(db.scalars(select(DomainOrder)).all()), len(db.scalars(select(Audit)).all())
        baseline = count()
        self.assertEqual(self.client.get(receipt_path, params=intent).status_code, 404)
        for change in ({"years": True}, {"years": 1.0}, {"years": "2"},
                       {"years": 11}, {"domain_name": "Reviewed.Invalid"},
                       {"domain_name": "https://reviewed.invalid"},
                       {"operation": "Transfer"}, {"order_id": str(UUID(int=1))},
                       {"provider": "manual"}, {"status": "completed"}):
            self.assertEqual(self.client.post(path, json={**intent, **change}).status_code, 422, change)
        for token in ("reader", "manage-only", "other"):
            headers = {"Authorization": "Bearer " + token}
            self.assertEqual(self.client.post(path, json=intent, headers=headers).status_code, 403)
            self.assertEqual(self.client.get(receipt_path, params=intent, headers=headers).status_code, 403)
        self.assertEqual(self.client.post(path, json={**intent, "operation": "renew"}).status_code, 409)
        self.assertEqual(count(), baseline)
        result = self.client.post(path, json=intent)
        self.assertEqual(result.status_code, 200, result.text)
        expected = {**intent, "tenant_id": str(self.first), "status": "pending", "dispatch_attempted": False}
        self.assertEqual(result.json(), expected)
        self.assertIn("no-store", result.headers["cache-control"])
        self.assertEqual(count(), (baseline[0] + 1, baseline[1] + 1))
        self.assertEqual(self.client.post(path, json={**intent, "order_id": str(uuid4())}).status_code, 409)
        for method in ("get", "post"):
            route = receipt_path if method == "get" else path
            key = "params" if method == "get" else "json"
            send = getattr(self.client, method)
            self.assertEqual(send(route, **{key: {**intent, "years": 3}}).status_code, 409)
        self.plan = Package(self.second, True, 1, 2)
        self.assertEqual(self.client.get(receipt_path, params=intent).json(), expected)
        self.assertEqual(self.client.post(path, json=intent).json(), expected)
        observer = {"Authorization": "Bearer observer"}
        self.assertEqual(self.client.get(receipt_path, params=intent, headers=observer).status_code, 404)
        foreign = {"Authorization": "Bearer other"}
        foreign_path = path.replace(str(self.first), str(self.second))
        self.assertEqual(self.client.get(foreign_path + "/receipt", params=intent, headers=foreign).status_code, 404)
        self.assertEqual(self.client.post(foreign_path, json=intent, headers=foreign).status_code, 409)
        self.assertEqual(count(), (baseline[0] + 1, baseline[1] + 1))
        # A matched ID cannot hide a changed local audit or imply provider proof.
        with self.sessions.begin() as db:
            event = db.scalar(select(Audit).where(Audit.resource == UUID(intent["order_id"])))
            event.details = {**event.details, "years": 3}
        self.assertEqual(self.client.get(receipt_path, params=intent).status_code, 409)
        self.assertEqual(self.client.post(path, json=intent).status_code, 409)
        self.assertEqual(count(), (baseline[0] + 1, baseline[1] + 1))

    def test_reviewed_certificate_request_is_local_exact_and_actor_bound(self):
        path = self.prefix + "/certificate-review"
        query = {"name": "example.invalid"}
        self.create("external")
        self.assertEqual(self.client.get(path, params=query).status_code, 409)
        self.assertTrue(self.client.post(self.url + "/verify").json()["verified"])
        self.txt.clear()  # The review never interrogates DNS again.
        before = self.client.get(self.url).json()
        with self.sessions() as db:
            audit_count = len(db.scalars(select(Audit)).all())
        for token in ("reader", "manage-only", "other"):
            h = {"Authorization": "Bearer " + token}
            self.assertEqual(self.client.get(path, params=query, headers=h).status_code, 403)
        self.assertEqual(self.client.get(path, params={"name": "Example.Invalid"}).status_code, 422)
        self.assertEqual(self.client.get(path, params={"name": "absent.invalid"}).status_code, 404)
        prepared = self.client.get(path, params=query)
        self.assertEqual(prepared.status_code, 200, prepared.text)
        self.assertIn("no-store", prepared.headers["cache-control"])
        intent = prepared.json()
        self.assertEqual(intent["domain_id"], self.data["id"])
        self.assertEqual(intent["tenant_id"], str(self.first))
        self.assertEqual(intent["dns_mode"], "external")
        self.assertEqual(intent["name"], query["name"])
        self.assertEqual(intent["zone_revision"], before["revision"])
        receipt_path = path + "/receipt"
        ref = {"request_id": intent["request_id"]}
        self.assertEqual(self.client.get(receipt_path, params=ref).status_code, 404)
        for changed in ({"zone_revision": 1}, {"name": "elsewhere.invalid"}, {"dns_mode": "platform"}):
            self.assertEqual(self.client.post(path, json={**intent, **changed}).status_code, 409)
        for changed in ({"actor_id": str(uuid4())}, {"tenant_id": str(self.second)}):
            self.assertEqual(self.client.post(path, json={**intent, **changed}).status_code, 403)
        self.assertEqual(self.client.post(path, json={**intent, "issued": True}).status_code, 422)
        self.assertEqual(self.client.post(path, json={**intent, "zone_revision": True}).status_code, 422)
        self.plan = Package(self.second, True, 1, 2)
        self.assertEqual(self.client.post(path, json=intent).status_code, 402)
        self.plan = Package(self.first, True, 1, 2)
        with self.sessions() as db:
            self.assertEqual(len(db.scalars(select(Audit)).all()), audit_count)
            self.assertIsNone(db.get(RenewalReview, UUID(self.data["id"])))
        reply = self.client.post(path, json=intent)
        self.assertEqual(reply.status_code, 200, reply.text)
        expected = reply.json()
        self.assertEqual(expected, dict(review=intent, status="pending", issued=False,
                                        requested_at=expected["requested_at"]))
        self.assertEqual(self.client.get(receipt_path, params=ref).json(), expected)
        self.assertEqual(self.client.get(self.url).json(), before)
        self.assertEqual(self.client.post(path, json=intent).status_code, 409)
        self.assertEqual(self.client.get(path, params=query).status_code, 409)
        observer = {"Authorization": "Bearer observer"}
        self.assertEqual(self.client.get(receipt_path, params=ref, headers=observer).status_code, 404)
        foreign = {"Authorization": "Bearer other"}
        self.assertEqual(self.client.get(receipt_path.replace(str(self.first), str(self.second)),
                                         params=ref, headers=foreign).status_code, 404)
        # Receipt lookup remains a local operation during a package outage.
        self.plan = None
        self.assertEqual(self.client.get(receipt_path, params=ref).json(), expected)
        with self.sessions.begin() as db:
            events = db.scalars(select(Audit)).all()
            self.assertEqual(len(events), audit_count + 1)
            pending = db.get(RenewalReview, UUID(self.data["id"]))
            self.assertEqual(str(pending.actor), intent["actor_id"])
            event = db.get(Audit, UUID(intent["request_id"]))
            self.assertEqual(event.details, expected)
            event.details = {**event.details, "issued": True}
        self.assertEqual(self.client.get(receipt_path, params=ref).status_code, 409)

    def test_orphaned_renewal_audit_requires_reconciliation_not_replacement(self):
        self.verified()
        path = self.prefix + "/certificate-review"
        self.assertEqual(self.client.post(self.url + "/renewal-review").status_code, 202)
        # Deliberate synthetic corruption only; never a repair strategy.
        with self.sessions.begin() as db:
            db.delete(db.get(RenewalReview, UUID(self.data["id"])))
        self.assertEqual(self.client.get(path, params={"name": "example.invalid"}).status_code, 409)
        with self.sessions() as db:
            self.assertIsNone(db.get(RenewalReview, UUID(self.data["id"])))

    def test_legacy_certificate_review_is_not_fabricated_as_new_receipt(self):
        self.verified()
        path = self.prefix + "/certificate-review"
        review = self.client.get(path, params={"name": "example.invalid"}).json()
        self.assertEqual(self.client.post(self.url + "/renewal-review").status_code, 202)
        self.assertEqual(self.client.post(path, json=review).status_code, 409)
        self.assertEqual(self.client.get(path + "/receipt",
            params={"request_id": review["request_id"]}).status_code, 404)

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
