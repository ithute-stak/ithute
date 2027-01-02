from dataclasses import replace
from datetime import datetime, timezone, timedelta
from unittest import TestCase
from types import SimpleNamespace
from uuid import uuid4
from time import time
from fastapi import HTTPException
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool
from ithute_shared import ProductSession
from ithute_developer import create_app
from ithute_developer.service import Developer, Entitlement, Reference, digest
from ithute_developer.storage import (
    Base,
    Account,
    Request,
    AuditLog,
    ApiKey,
    Client,
    Subscription,
)
from ithute_developer.access import request_history, request_access


class DeveloperCases(TestCase):
    def setUp(self):
        engine = create_engine(
            "sqlite://",
            connect_args={"check_same_thread": False},
            poolclass=StaticPool,
            execution_options={"schema_translate_map": {"developer": None}},
        )
        Base.metadata.create_all(engine)
        self.sessions = sessionmaker(engine)
        self.tenant, self.other, self.user, self.owner = (
            uuid4(),
            uuid4(),
            uuid4(),
            uuid4(),
        )
        with self.sessions.begin() as db:
            db.add_all(Account(tenant_id=t) for t in (self.tenant, self.other))
        self.grant = Entitlement(
            self.tenant,
            self.user,
            "email",
            True,
            True,
            frozenset({"mail.read", "events:mail.received"}),
            1,
        )
        self.ref = Reference(self.tenant, self.user, "email", uuid4())
        self.service = Developer(
            self.sessions, lambda *_: self.grant, lambda *_: self.ref
        )

        async def verify(token):
            if token not in ("user", "self", "owner", "other", "low", "reader"):
                return None
            tenant = self.other if token == "other" else self.tenant
            subject = self.owner if token in ("owner", "low") else self.user
            rights = (
                {"developer.read", "developer.request", "developer.keys"}
                if token != "reader"
                else {"developer.read"}
            )
            if token in ("owner", "self", "low", "other"):
                rights.update(
                    {
                        "developer.review",
                        "platform.owner",
                        "developer.clients",
                        "developer.webhooks",
                    }
                )
                if token != "low":
                    rights.add("developer.step_up")
            return ProductSession(
                "developer",
                str(subject),
                str(tenant),
                frozenset(rights),
                int(time()) + 120,
            )

        self.c = self.enterContext(
            TestClient(create_app(verify=verify, service=self.service))
        )
        self.login("user")
        self.root = f"/api/v1/developer/tenants/{self.tenant}"
        self.req = self.root + "/requests"
        self.keys = self.root + "/keys"
        self.apply = dict(
            product="email", justification="Synthetic service integration"
        )
        self.payload = dict(
            product="email", scopes=["mail.read"], name="Fixture", expires_in_days=1
        )

    def login(self, token):
        self.c.headers["Authorization"] = "Bearer " + token

    def submit(self):
        result = self.c.post(self.req, json=self.apply)
        self.assertEqual(result.status_code, 201, result.text)
        return self.req + "/" + result.json()["id"] + "/decision"

    def approved(self):
        path = self.submit()
        self.login("owner")
        self.assertEqual(
            self.c.post(path, json={"decision": "approved"}).status_code, 200
        )
        self.login("user")

    def issue(self):
        self.approved()
        result = self.c.post(self.keys, json=self.payload)
        self.assertEqual(result.status_code, 201)
        self.assertIn("no-store", result.headers["Cache-Control"])
        return result.json()

    def test_reviewed_application_replay_history_and_legacy_compatibility(self):
        path = self.root + "/reviewed-requests"
        intent = dict(self.apply, request_id=str(uuid4()))
        read = path + "/receipt?request_id=" + intent["request_id"]
        self.assertEqual(self.c.get(read).status_code, 404)
        for actor in ("reader", "other"):
            self.login(actor)
            self.assertEqual(self.c.post(path, json=intent).status_code, 403)
            self.assertEqual(self.c.get(read).status_code, 403)
        self.login("user")
        for invalid in ({"request_id": str(self.tenant)[:-1]}, {"owner_user_id": str(self.owner)},
                        {"justification": "Invalid secret\x00 characters"}):
            self.assertEqual(self.c.post(path, json=intent | invalid).status_code, 422)
        accepted = self.c.post(path, json=intent)
        self.assertEqual(accepted.status_code, 200)
        receipt = accepted.json()
        self.assertEqual(receipt, dict(intent, version=1, tenant_id=str(self.tenant),
            owner_user_id=str(self.user), audit_id=receipt["audit_id"],
            status_at_creation="pending", credential_issued=False))
        self.assertIn("no-store", accepted.headers["Cache-Control"])
        self.assertEqual(self.c.get(read).json(), receipt)
        self.assertEqual(self.c.post(path, json=intent).json(), receipt)
        self.assertEqual(self.c.post(path, json=intent | {"justification": "Another independent request"}).status_code, 409)
        self.assertEqual(self.c.post(self.req, json=self.apply).status_code, 409)
        self.login("owner")
        self.assertEqual(self.c.get(read).status_code, 404)
        pending = self.c.get(self.root + "/reviews/pending").json()["items"]
        self.assertEqual(pending[0]["id"], intent["request_id"])
        self.assertEqual(self.c.post(self.req + "/" + intent["request_id"] + "/decision",
                                     json={"decision": "approved"}).status_code, 200)
        # Legacy approved-client preview must still see the normal request and
        # decision audit pair; the versioned marker is not a second approval.
        self.assertEqual(self.c.get(self.root + "/clients/approval?request_id=" + intent["request_id"]).status_code, 200)
        self.login("user")
        self.grant = None
        self.assertEqual(self.c.get(read).json(), receipt)
        self.assertEqual(self.c.post(path, json=intent).json(), receipt)
        self.assertEqual(self.c.post(path, json=intent | {"request_id": str(uuid4())}).status_code, 403)
        with self.sessions.begin() as db:
            self.assertEqual(len(db.scalars(select(Request)).all()), 1)
            self.assertEqual(len(db.scalars(select(AuditLog)).all()), 3)
            for model in (ApiKey, Client, Subscription):
                self.assertIsNone(db.scalar(select(model)))
            row = db.scalars(select(Request)).one()
            row.justification = "Fixture changed after capture"
        self.assertEqual(self.c.get(read).status_code, 409)
        self.assertEqual(self.c.post(path, json=intent).status_code, 409)
        with self.sessions.begin() as db:
            row = db.scalars(select(Request)).one()
            row.justification = intent["justification"]
            marker = db.scalar(select(AuditLog).where(AuditLog.action.like("access.request.reviewed.v1.%")))
            db.delete(marker)
        # An owned row without its v1 marker is not a verified empty slot.
        self.assertEqual(self.c.get(read).status_code, 409)
        self.assertEqual(self.c.post(path, json=intent).status_code, 409)

    def test_reviewed_and_legacy_application_share_rolling_limit(self):
        path = self.root + "/reviewed-requests"
        original = self.submit()
        self.login("owner")
        self.assertEqual(self.c.post(original, json={"decision": "rejected"}).status_code, 200)
        self.login("user")
        self.assertEqual(self.c.get(path + "/receipt?request_id=" + original.split("/")[-2]).status_code, 409)
        self.assertEqual(self.c.post(path, json=self.apply | {"request_id": original.split("/")[-2]}).status_code, 409)
        for _ in range(4):
            intent = self.apply | {"request_id": str(uuid4())}
            receipt = self.c.post(path, json=intent)
            self.assertEqual(receipt.status_code, 200)
            self.login("owner")
            self.assertEqual(self.c.post(self.req + "/" + intent["request_id"] + "/decision",
                                         json={"decision": "rejected"}).status_code, 200)
            self.login("user")
            self.assertEqual(self.c.post(path, json=intent).json(), receipt.json())
        self.assertEqual(self.c.post(path, json=self.apply | {"request_id": str(uuid4())}).status_code, 429)
        self.assertEqual(self.c.post(self.req, json=self.apply).status_code, 429)

    def test_registration_requires_a_current_independent_approval(self):
        path = self.submit()
        request_id = path.split("/")[-2]
        peek = self.root + "/clients/approval?request_id=" + request_id
        register = self.root + "/clients/registration"
        self.login("owner")
        self.assertEqual(self.c.get(peek).status_code, 409)
        self.assertEqual(
            self.c.post(path, json={"decision": "approved"}).status_code, 200
        )
        result = self.c.get(peek)
        self.assertIn("no-store", result.headers["cache-control"])
        self.assertEqual(
            result.json(),
            dict(
                request_id=request_id,
                tenant_id=str(self.tenant),
                owner_user_id=str(self.user),
                requested_product="email",
                scopes=["events:mail.received", "mail.read"],
            ),
        )
        data = dict(
            result.json(), name="Local app", client_id="app.one", scopes=["mail.read"]
        )
        for actor in ("reader", "low", "user", "self", "other"):
            self.login(actor)
            self.assertEqual(self.c.get(peek).status_code, 403)
            self.assertEqual(self.c.post(register, json=data).status_code, 403)
        self.login("owner")
        for change, status in (
            (dict(request_id=str(uuid4())), 404),
            (dict(tenant_id=str(self.other)), 409),
            (dict(owner_user_id=str(self.owner)), 409),
            (dict(requested_product="billing"), 409),
            (dict(scopes=["mail.send"]), 403),
            (dict(scopes=["mail.read"] * 2), 422),
            (dict(client_id="../scope"), 422),
            (dict(credential=True), 422),
        ):
            self.assertEqual(
                self.c.post(register, json=data | change).status_code, status
            )
        with self.sessions() as db:
            self.assertIsNone(db.scalar(select(Client)))
        result = self.c.post(register, json=data)
        self.assertEqual(result.status_code, 200)
        receipt = result.json()
        self.assertEqual(receipt, dict(data, id=receipt["id"], credential_issued=False))
        self.assertEqual(self.c.post(register, json=data).json(), receipt)
        self.assertEqual(
            self.c.post(register, json=dict(data, name="Changed")).status_code, 409
        )
        initial = self.grant
        for change in (
            dict(active=False),
            dict(product="billing"),
            dict(scopes=frozenset()),
        ):
            self.grant = replace(initial, **change)
            self.assertEqual(self.c.post(register, json=data).status_code, 403)
        self.grant = initial
        self.assertEqual(
            self.c.delete(self.root + "/clients/" + receipt["id"]).status_code, 204
        )
        self.assertEqual(self.c.post(register, json=data).status_code, 409)
        with self.sessions() as db:
            self.assertFalse(db.scalars(select(Client)).one().active)
            self.assertIsNone(db.scalar(select(ApiKey)))
            self.assertIsNone(db.scalar(select(Subscription)))

    def test_disabled_stage_and_read_only_receipt_during_unavailability(self):
        path = self.submit()
        request_id = path.split("/")[-2]
        self.login("owner")
        self.assertEqual(self.c.post(path, json={"decision": "approved"}).status_code, 200)
        approval = self.c.get(self.root + "/clients/approval", params={"request_id": request_id}).json()
        data = dict(approval, name="Synthetic stage", client_id="stage.one", scopes=["mail.read"])
        stage = self.root + "/clients/staged-registrations"
        url = stage + "/receipt"
        query = {"request_id": request_id, "client_id": data["client_id"]}
        self.assertEqual(self.c.get(url, params=query).status_code, 404)
        for token in ("reader", "low", "user", "self", "other"):
            self.login(token)
            self.assertEqual(self.c.post(stage, json=data).status_code, 403)
            self.assertEqual(self.c.get(url, params=query).status_code, 403)
        self.login("owner")
        for change, code in (
            ({"tenant_id": str(self.other)}, 409), ({"owner_user_id": str(self.owner)}, 409),
            ({"scopes": ["mail.write"]}, 403), ({"scopes": ["mail.read", "mail.read"]}, 422),
            ({"active": True}, 422),
        ):
            self.assertEqual(self.c.post(stage, json=data | change).status_code, code)
        saved = self.c.post(stage, json=data)
        self.assertEqual(saved.status_code, 200, saved.text)
        expected = dict(data, id=saved.json()["id"], active=False, credential_issued=False)
        self.assertEqual(saved.json(), expected)
        initial = self.grant
        self.grant = replace(initial, active=False)
        self.assertEqual(self.c.get(url, params=query).json(), expected)
        self.assertIn("no-store", self.c.get(url, params=query).headers["Cache-Control"])
        self.assertEqual(self.c.post(stage, json=data).json(), expected)
        self.assertEqual(self.c.post(stage, json=data | {"name": "Changed"}).status_code, 409)
        self.assertEqual(self.c.post(stage, json=data | {"client_id": "new.stage"}).status_code, 403)
        self.grant = initial
        # Legacy registration cannot activate or replace an already staged
        # client; even the elevated webhook role cannot subscribe while disabled.
        self.assertEqual(self.c.post(self.root + "/clients/registration", json=data).status_code, 409)
        self.assertEqual(self.c.post(self.root + "/webhooks", json={
            "client": expected["id"], "event": "mail.received",
            "target": "https://fixture.invalid/event", "reference_id": str(self.ref.id),
        }).status_code, 404)
        with self.sessions() as db:
            row = db.scalar(select(Client))
            self.assertFalse(row.active)
            self.assertEqual(row.client_id, data["client_id"])
            self.assertEqual(len(db.scalars(select(AuditLog)).all()), 3)
            self.assertIsNone(db.scalar(select(ApiKey)))
            self.assertIsNone(db.scalar(select(Subscription)))
        with self.sessions.begin() as db:
            db.scalar(select(Client)).name = "Different"
        self.assertEqual(self.c.get(url, params=query).status_code, 409)
        self.assertEqual(self.c.post(stage, json=data).status_code, 409)

    def prepare_impact(self):
        self.login("owner")
        with self.sessions.begin() as db:
            for tenant in (self.tenant, self.other):
                client = Client(
                    tenant_id=tenant,
                    owner_user_id=self.user,
                    product="email",
                    client_id="demo.app",
                    name="Demo",
                    scopes=["events:mail.received"],
                )
                db.add(client)
                db.flush()
                for enabled in (True, False):
                    db.add(
                        Subscription(
                            tenant_id=tenant,
                            owner_user_id=self.user,
                            product="email",
                            client=client.id,
                            event="mail.received",
                            target=f"https://private.invalid/{enabled}",
                            reference_id=uuid4(),
                            active=enabled,
                        )
                    )
        path = self.root + "/clients/status?client_id=demo.app"
        response = self.c.get(path)
        self.assertEqual(response.status_code, 200)
        self.assertIn("no-store", response.headers["cache-control"])
        self.assertNotIn("private.invalid", response.text)
        self.assertNotIn("reference_id", response.text)
        data = response.json()
        self.assertTrue(data["active"])
        self.assertEqual((data["webhooks"], data["active_webhooks"]), (2, 1))
        selection = {
            k: data[k]
            for k in (
                "tenant_id",
                "owner_user_id",
                "id",
                "requested_product",
                "client_id",
                "review",
            )
        }
        return path, self.root + "/clients/disable", selection

    def test_reviewed_disabling_requires_independent_scoped_access(self):
        path, save, data = self.prepare_impact()
        for actor in ("reader", "low", "self", "user", "other"):
            self.login(actor)
            self.assertEqual(self.c.get(path).status_code, 403)
            self.assertEqual(self.c.post(save, json=data).status_code, 403)
        self.login("owner")
        self.assertEqual(
            self.c.get(path.replace("demo.app", "unknown")).status_code, 404
        )
        for change in [
            dict(owner_user_id=str(self.owner)),
            dict(id=str(uuid4())),
            dict(requested_product="billing"),
            dict(tenant_id=str(self.other)),
            dict(review="0" * 64),
        ]:
            self.assertEqual(self.c.post(save, json=data | change).status_code, 409)
        self.assertEqual(
            self.c.post(save, json=data | dict(active=True)).status_code, 422
        )
        self.assertTrue(self.c.get(path).json()["active"])

    def test_review_rejects_same_count_webhook_replacement_and_stale_scope(self):
        path, save, data = self.prepare_impact()
        with self.sessions.begin() as db:
            db.scalar(
                select(Subscription).filter_by(tenant_id=self.tenant, active=True)
            ).reference_id = uuid4()
        self.assertEqual(self.c.post(save, json=data).status_code, 409)
        data["review"] = self.c.get(path).json()["review"]
        with self.sessions.begin() as db:
            db.scalar(select(Client).filter_by(tenant_id=self.tenant)).scopes = [
                "mail.read"
            ]
        self.assertEqual(self.c.post(save, json=data).status_code, 409)
        with self.sessions() as db:
            self.assertIsNone(db.scalar(select(AuditLog)))
            self.assertTrue(all(c.active for c in db.scalars(select(Client))))

    def test_disable_during_policy_outage_is_local_and_replay_safe(self):
        path, save, data = self.prepare_impact()
        self.grant = None
        response = self.c.post(save, json=data)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), dict(data, disabled_webhooks=1, active=False))
        self.assertEqual(self.c.post(save, json=data).status_code, 409)
        status = self.c.get(path).json()
        self.assertFalse(status["active"])
        self.assertEqual(status["active_webhooks"], 0)
        with self.sessions() as db:
            events = db.scalars(select(AuditLog)).all()
            self.assertCountEqual(
                [e.action for e in events], ["client.disable", "webhook.disable"]
            )
            self.assertTrue(
                all(
                    e.tenant_id == self.tenant and e.actor_user_id == self.owner
                    for e in events
                )
            )
            self.assertTrue(
                db.scalar(select(Client).filter_by(tenant_id=self.other)).active
            )
            self.assertEqual(
                [
                    h.tenant_id
                    for h in db.scalars(select(Subscription).filter_by(active=True))
                ],
                [self.other],
            )
        with self.sessions.begin() as db:
            db.scalar(select(Subscription).filter_by(tenant_id=self.tenant)).active = (
                True
            )
        self.assertEqual(self.c.get(path).status_code, 409)

    def test_client_preview_rejects_contradictory_history(self):
        path = self.submit()
        request_id = path.split("/")[-2]
        self.login("owner")
        self.assertEqual(
            self.c.post(path, json={"decision": "approved"}).status_code, 200
        )
        with self.sessions.begin() as db:
            db.add(
                AuditLog(
                    actor_user_id=self.owner,
                    tenant_id=self.tenant,
                    action="access.rejected",
                    resource_type="access_requests",
                    resource_id=request_id,
                )
            )
        self.assertEqual(
            self.c.get(
                self.root + "/clients/approval?request_id=" + request_id
            ).status_code,
            409,
        )

    def test_approval(self):
        path = self.submit()
        self.assertEqual(self.c.post(self.req, json=self.apply).status_code, 409)
        self.assertEqual(self.c.post(self.keys, json=self.payload).status_code, 403)
        for actor in ("user", "low", "self"):
            self.login(actor)
            self.assertEqual(
                self.c.post(path, json={"decision": "approved"}).status_code, 403
            )
        self.login("owner")
        self.assertEqual(
            self.c.post(path, json={"decision": "approved"}).status_code, 200
        )
        self.assertEqual(
            self.c.post(path, json={"decision": "rejected"}).status_code, 409
        )
        with self.sessions() as db:
            for table in (ApiKey, Client, Subscription):
                self.assertIsNone(db.scalar(select(table)))

    def test_identity(self):
        initial = self.grant
        for self.grant in (
            None,
            replace(initial, tenant=self.other),
            replace(initial, subject=self.owner),
            replace(initial, verified_email=False),
            replace(initial, active=False),
        ):
            self.assertEqual(self.c.post(self.req, json=self.apply).status_code, 403)

    def test_daily(self):
        for _ in range(5):
            path = self.submit()
            self.login("owner")
            self.assertEqual(
                self.c.post(path, json={"decision": "rejected"}).status_code, 200
            )
            self.login("user")
        self.assertEqual(self.c.post(self.req, json=self.apply).status_code, 429)

    def test_disclosure_and_revocation(self):
        result = self.issue()
        raw = result["key"]
        listing = self.c.get(self.keys)
        self.assertNotIn(raw, listing.text)
        self.assertNotIn(digest(raw), listing.text)
        self.assertIsNone(listing.json()[0]["key"])
        with self.sessions() as db:
            key = db.scalars(select(ApiKey)).one()
            self.assertEqual(key.key_hash, digest(raw))
            self.assertEqual(key.prefix, raw[:12])
        self.assertEqual(
            self.service.authenticate(raw, self.tenant, "email", "mail.read"), self.user
        )
        self.assertEqual(self.c.post(self.keys, json=self.payload).status_code, 409)
        for _ in range(2):
            self.assertEqual(
                self.c.delete(self.keys + "/" + result["id"]).status_code, 204
            )
        with self.assertRaises(HTTPException):
            self.service.authenticate(raw, self.tenant, "email", "mail.read")
        with self.sessions() as db:
            self.assertEqual(
                list(db.scalars(select(AuditLog.action))).count("api_key.revoke"), 1
            )

    def test_scope_and_expiry(self):
        raw = self.issue()["key"]
        for args in [
            (self.other, "email", "mail.read"),
            (self.tenant, "dns", "mail.read"),
            (self.tenant, "email", "mail.write"),
        ]:
            with self.assertRaises(HTTPException):
                self.service.authenticate(raw, *args)
        initial = self.grant
        self.grant = replace(initial, scopes=frozenset())
        with self.assertRaises(HTTPException):
            self.service.authenticate(raw, self.tenant, "email", "mail.read")
        self.grant = initial
        with self.sessions.begin() as db:
            db.scalar(select(ApiKey)).expires_at = datetime.now(
                timezone.utc
            ) - timedelta(seconds=1)
        with self.assertRaises(HTTPException):
            self.service.authenticate(raw, self.tenant, "email", "mail.read")

    def test_isolation(self):
        result = self.issue()
        self.login("owner")
        path = self.keys + "/" + result["id"]
        self.assertEqual(self.c.delete(path).status_code, 404)
        self.login("other")
        self.assertEqual(self.c.delete(path).status_code, 403)
        self.assertEqual(
            self.c.delete(path.replace(str(self.tenant), str(self.other))).status_code,
            404,
        )
        self.login("user")
        self.assertFalse(self.c.get(self.keys).json()[0]["revoked"])

    def test_webhook(self):
        self.approved()
        path = self.root + "/clients"
        client = dict(
            product="email",
            client_id="fixture",
            name="Fixture",
            scopes=["events:mail.received"],
            owner_user_id=str(self.user),
        )
        self.assertEqual(self.c.post(path, json=client).status_code, 403)
        self.login("owner")
        self.assertEqual(
            self.c.post(path, json=dict(client, scopes=["mail.write"])).status_code, 403
        )
        key = self.c.post(path, json=client).json()["id"]
        hooks = self.root + "/webhooks"
        row = dict(
            client=key,
            event="mail.received",
            target="https://hooks.example.invalid/events",
            reference_id=str(self.ref.id),
        )
        for changes, status in [
            (dict(event="mail.sent"), 403),
            (dict(reference_id=str(uuid4())), 404),
            (dict(target="http://example.invalid"), 422),
        ]:
            self.assertEqual(
                self.c.post(hooks, json=dict(row, **changes)).status_code, status
            )
        self.assertFalse(self.c.post(hooks, json=row).json()["active"])
        self.assertEqual(self.c.post(hooks, json=row).status_code, 409)
        self.assertEqual(self.c.delete(path + "/" + key).status_code, 204)
        self.assertEqual(self.c.post(hooks, json=row).status_code, 404)
        self.login("user")
        self.assertEqual(len(self.c.get(hooks).json()), 1)

    def reviewed_webhook(self):
        self.approved()
        self.login("owner")
        result = self.c.post(self.root + "/clients", json=dict(
            product="email", client_id="fixture.reviewed", name="Synthetic client",
            scopes=["events:mail.received"], owner_user_id=str(self.user),
        ))
        self.assertEqual(result.status_code, 201)
        return dict(request_id=str(uuid4()), tenant_id=str(self.tenant),
                    client=result.json()["id"], owner_user_id=str(self.user),
                    requested_product="email", event="mail.received",
                    target="https://hooks.example.invalid/events",
                    reference_id=str(self.ref.id))

    def test_reviewed_webhook_exact_stage_and_readback(self):
        intent = self.reviewed_webhook()
        preview = self.root + "/webhooks/review-client"
        stage = self.root + "/webhooks/staged-registrations"
        receipt = stage + "/receipt"
        query = {"request_id": intent["request_id"]}
        self.assertEqual(self.c.get(receipt, params=query).status_code, 404)
        reviewed = self.c.get(preview, params={"client_id": intent["client"]})
        self.assertEqual(reviewed.status_code, 200)
        self.assertEqual(reviewed.json(), {
            **{k: intent[k] for k in ("client", "tenant_id", "owner_user_id", "requested_product")},
            "events": ["mail.received"],
        })
        for changes, status in (
            ({"tenant_id": str(self.other)}, 403),
            ({"owner_user_id": str(self.owner)}, 409),
            ({"requested_product": "other"}, 409),
            ({"product": "developer"}, 422),
            ({"event": "mail.sent"}, 403),
            ({"target": "https://hooks.example.invalid"}, 422),
            ({"target": "https://hooks.example.invalid/events?token=fixture"}, 422),
            ({"reference_id": str(uuid4())}, 404),
            ({"active": True}, 422),
        ):
            with self.subTest(changes=changes):
                self.assertEqual(self.c.post(stage, json={**intent, **changes}).status_code, status)
        for role in ("user", "reader", "low", "other"):
            self.login(role)
            self.assertEqual(self.c.post(stage, json=intent).status_code, 403)
        self.login("self")
        self.assertEqual(self.c.get(preview, params={"client_id": intent["client"]}).status_code, 403)
        self.assertEqual(self.c.post(stage, json=intent).status_code, 403)
        self.login("owner")
        result = self.c.post(stage, json=intent)
        self.assertEqual(result.status_code, 200, result.text)
        expected = dict(intent, active=False, delivery_enabled=False)
        self.assertEqual(result.json(), expected)
        self.assertIn("no-store", result.headers["Cache-Control"])
        self.grant = self.ref = None
        self.assertEqual(self.c.get(receipt, params=query).json(), expected)
        self.assertEqual(self.c.post(stage, json=intent).json(), expected)
        self.assertEqual(self.c.post(stage, json={**intent, "target":
            "https://hooks.example.invalid/other"}).status_code, 409)
        self.login("self")
        self.assertEqual(self.c.get(receipt, params=query).status_code, 404)
        self.assertEqual(self.c.post(stage, json=intent).status_code, 409)
        self.login("other")
        other_path = receipt.replace(str(self.tenant), str(self.other))
        self.assertEqual(self.c.get(other_path, params=query).status_code, 404)
        with self.sessions() as db:
            rows = db.scalars(select(Subscription)).all()
            self.assertEqual(len(rows), 1)
            self.assertFalse(rows[0].active)
            self.assertIsNone(db.scalar(select(ApiKey)))
            events = db.scalars(select(AuditLog).where(
                AuditLog.resource_type == "webhooks")).all()
            self.assertEqual(len(events), 1)
            self.assertEqual(events[0].actor_user_id, self.owner)
            self.assertTrue(events[0].action.startswith("webhook.stage.v1."))
        self.login("owner")
        self.assertEqual(self.c.delete(self.root + "/clients/" + intent["client"]).status_code, 204)
        # Historical disabled registration is still identifiable, even after
        # the client is disabled and optional providers are unavailable.
        self.assertEqual(self.c.get(receipt, params=query).json(), expected)
        with self.sessions.begin() as db:
            db.scalar(select(Subscription)).target = "https://hooks.example.invalid/changed"
        self.assertEqual(self.c.get(receipt, params=query).status_code, 409)

    def test_reviewed_webhook_refuses_inconsistent_approval_history(self):
        intent = self.reviewed_webhook()
        stage = self.root + "/webhooks/staged-registrations"
        with self.sessions.begin() as db:
            request = db.scalar(select(Request).where(
                Request.tenant_id == self.tenant,
                Request.owner_user_id == self.user,
                Request.status == "approved"))
            db.add(AuditLog(tenant_id=self.tenant, actor_user_id=self.owner,
                action="access.rejected", resource_type="access_requests",
                resource_id=str(request.id)))
        self.assertEqual(self.c.get(self.root + "/webhooks/review-client",
            params={"client_id": intent["client"]}).status_code, 409)
        self.assertEqual(self.c.post(stage, json=intent).status_code, 409)
        with self.sessions() as db:
            self.assertIsNone(db.scalar(select(Subscription)))
            self.assertIsNone(db.scalar(select(AuditLog).where(
                AuditLog.resource_type == "webhooks")))

    def test_reviewed_webhook_cannot_adopt_legacy_row_or_duplicate_target(self):
        intent = self.reviewed_webhook()
        legacy = self.root + "/webhooks"
        stage = legacy + "/staged-registrations"
        result = self.c.post(legacy, json={k: intent[k] for k in (
            "client", "event", "target", "reference_id")})
        self.assertEqual(result.status_code, 201)
        legacy_id = result.json()["id"]
        self.assertEqual(self.c.get(stage + "/receipt", params={
            "request_id": legacy_id}).status_code, 404)
        self.assertEqual(self.c.post(stage, json={**intent, "request_id": legacy_id}).status_code, 409)
        self.assertEqual(self.c.post(stage, json=intent).status_code, 409)
        with self.sessions() as db:
            self.assertEqual(len(db.scalars(select(Subscription)).all()), 1)

    def test_host_proxy(self):
        for status in (401, 403, 409, 422, 429, 500):

            def upstream(*args, **kwargs):
                return SimpleNamespace(status_code=status)

            with self.assertRaises(HTTPException) as caught:
                request_access(
                    upstream, "fixture", SimpleNamespace(model_dump=lambda: {})
                )
            self.assertEqual(
                caught.exception.status_code, 502 if status == 500 else status
            )

        def unavailable(*args, **kwargs):
            raise TimeoutError

        with self.assertRaises(HTTPException) as caught:
            request_history(unavailable, "fixture")
        self.assertEqual(caught.exception.status_code, 503)
