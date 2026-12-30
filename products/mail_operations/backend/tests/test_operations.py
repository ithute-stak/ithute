from dataclasses import replace
from time import time
from uuid import UUID, uuid4
from ithute_mail_operations.service import active_identity
from unittest import TestCase
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool
from ithute_shared import ProductSession
from ithute_mail_operations import create_app
from ithute_mail_operations.service import (
    Domain,
    Package,
    QueueSnapshot,
    SigningKey,
    Operations,
)
from ithute_mail_operations.storage import (
    Account,
    Base,
    PendingSync,
    QueueReview,
    Mailbox,
)
from ithute_mail_operations.authentication import next_selector, MailDNSReconcileError
from ithute_mail_operations.queue import DeliveryQueue
from ithute_mail_operations.reputation import _score, sender_identity


class OperationsTest(TestCase):
    def setUp(self):
        engine = create_engine(
            "sqlite://",
            connect_args={"check_same_thread": False},
            poolclass=StaticPool,
            execution_options={"schema_translate_map": {"mail_operations": None}},
        )
        Base.metadata.create_all(engine)
        self.sessions = sessionmaker(engine)
        self.tenant, self.other, key, user = uuid4(), uuid4(), uuid4(), uuid4()
        with self.sessions.begin() as db:
            db.add_all(Account(tenant_id=t) for t in [self.tenant, self.other])
        self.domain = Domain(self.tenant, key, "example.invalid", "verified", True)
        self.plan = Package(self.tenant, True, 1, 5 * 1024**3)
        self.queue = QueueSnapshot(self.tenant, uuid4(), ("AB123*",))
        self.key = SigningKey(self.tenant, key, "s1", "cHVibGlj")
        service = Operations(
            self.sessions,
            lambda *_: self.domain,
            lambda t: self.plan,
            lambda p: "fixture-digest",
            "gateway.invalid",
            "mail.example.invalid",
            queue=lambda t: self.queue,
            signing_key=lambda *_: self.key,
        )

        self.service = service

        reviewer = uuid4()

        async def verify(token):
            if token not in ("owner", "reader", "other", "reviewer", "approver", "self"):
                return None
            rights = {"mail.read"}
            if token in ("reviewer", "approver", "self"):
                rights.add("mail.queue.approve")
            if token not in ("reader", "approver"):
                rights.update({"mail.manage", "mail.queue.read", "mail.queue.review"})
            return ProductSession(
                "mail_operations",
                str(reviewer if token in ("approver", "reviewer") else user),
                str(self.other if token == "other" else self.tenant),
                frozenset(rights),
                int(time()) + 120,
            )

        self.client = self.enterContext(
            TestClient(create_app(verify=verify, service=service))
        )
        self.client.headers["Authorization"] = "Bearer owner"
        self.prefix = f"/api/v1/mail_operations/tenants/{self.tenant}"
        self.boxes = self.prefix + "/mailboxes"
        self.routes = self.prefix + f"/domains/{key}/routing-preview"
        self.data = dict(
            local_part="Sales", password="Dummy-Password-41", domain_id=str(key)
        )

    def create(self):
        response = self.client.post(self.boxes, json=self.data)
        self.assertEqual(response.status_code, 201, response.text)
        self.assertNotIn("password", response.text)
        self.assertNotIn("fixture-digest", response.text)
        return self.boxes + "/" + response.json()["id"]

    def test_lifecycle(self):
        url = self.create()

        def routes():
            return self.client.get(self.routes).json()["routes"]["transport"]

        self.assertEqual(
            routes(), {"sales@example.invalid": "smtp:[gateway.invalid]:25"}
        )
        self.assertEqual(
            self.client.post(url + "/suspend").json()["status"], "suspended"
        )
        self.assertFalse(routes())
        self.assertEqual(self.client.post(url + "/restore").json()["status"], "active")
        self.assertTrue(routes())
        self.assertEqual(
            self.client.post(url + "/archive").json()["status"], "archived"
        )
        self.assertEqual(self.client.post(url + "/restore").status_code, 409)
        with self.sessions() as db:
            self.assertEqual(db.scalar(select(PendingSync)).revision, 4)
            self.assertEqual(
                db.scalar(select(Mailbox)).address, "sales@example.invalid"
            )

    def test_access(self):
        url = self.create()
        self.client.headers["Authorization"] = "Bearer reader"
        self.assertEqual(self.client.post(url + "/suspend").status_code, 403)
        self.assertEqual(self.client.get(self.prefix + "/queue").status_code, 403)
        self.client.headers["Authorization"] = "Bearer other"
        self.assertEqual(self.client.get(url).status_code, 403)
        other = url.replace(str(self.tenant), str(self.other))
        self.assertEqual(self.client.get(other).status_code, 404)
        self.assertEqual(self.client.post(other + "/archive").status_code, 404)

    def test_scope_checks(self):
        original = self.domain
        for change, status in [
            (dict(tenant_id=self.other), 404),
            (dict(id=uuid4()), 404),
            (dict(status="pending_verification"), 409),
            (dict(mail_enabled=False), 409),
        ]:
            self.domain = replace(original, **change)
            self.assertEqual(
                self.client.post(self.boxes, json=self.data).status_code, status
            )
        self.domain = original
        self.plan = replace(self.plan, tenant_id=self.other)
        self.assertEqual(self.client.post(self.boxes, json=self.data).status_code, 409)

    def test_limits(self):
        url = self.create()
        self.assertEqual(
            self.client.patch(url, json={"quota_bytes": 6 * 1024**3}).status_code, 409
        )
        self.assertEqual(
            self.client.post(
                self.boxes, json=dict(self.data, local_part="other")
            ).status_code,
            409,
        )
        self.assertEqual(self.client.get(url).json()["quota_bytes"], 5 * 1024**3)

    def test_invalid_credentials_and_node(self):
        for change in (
            dict(password="bad"),
            dict(local_part="a..b"),
            dict(storage_type="external"),
        ):
            self.assertEqual(
                self.client.post(
                    self.boxes, json=dict(self.data, **change)
                ).status_code,
                422,
            )
        self.assertEqual(
            self.client.post(
                self.boxes,
                json=dict(
                    self.data, storage_type="external", mail_node_id=str(uuid4())
                ),
            ).status_code,
            409,
        )
        self.assertFalse(self.client.get(self.boxes).json())

    def test_queue(self):
        path = self.prefix + "/queue/reviews"
        data = dict(snapshot_id=str(self.queue.id), queue_id="ab123", action="retry")
        for _ in range(2):
            self.assertFalse(self.client.post(path, json=data).json()["dispatched"])
        for changes, status in [
            (dict(queue_id="ZZZZZ"), 422),
            (dict(queue_id="AB124"), 409),
            (dict(action="delete"), 409),
            (dict(snapshot_id=str(uuid4())), 409),
        ]:
            self.assertEqual(
                self.client.post(path, json=dict(data, **changes)).status_code, status
            )
        self.queue = replace(self.queue, tenant_id=self.other)
        self.assertEqual(self.client.post(path, json=data).status_code, 503)
        with self.sessions() as db:
            self.assertEqual(len(db.scalars(select(QueueReview)).all()), 1)

    def test_decision_status_uses_stored_scope_and_never_dispatches(self):
        path = self.prefix + "/queue/reviews"
        data = dict(snapshot_id=str(self.queue.id), queue_id="AB123", action="retry")
        self.assertEqual(self.client.post(path + "/request", json=data).status_code, 200)
        url = path + f"/{self.queue.id}/AB123/retry/status"
        reviewer = {"Authorization": "Bearer reviewer"}
        for who in ("owner", "reader", "approver", "self"):
            with self.subTest(who=who):
                r = self.client.get(url, headers={"Authorization": "Bearer " + who})
                self.assertEqual(r.status_code, 403)
        for wrong, code in (
            (url.replace(str(self.tenant), str(self.other)), 403),
            (url.replace(str(self.queue.id), str(uuid4())), 404),
            (url.replace("AB123", "AB124"), 404),
            (url.replace("AB123", "ab123"), 422),
            (url.replace("retry", "delete"), 409),
        ):
            self.assertEqual(self.client.get(wrong, headers=reviewer).status_code, code)
        expected = dict(data, tenant_id=str(self.tenant), dispatched=False)
        reply = self.client.get(url, headers=reviewer)
        self.assertEqual(reply.json(), dict(expected, status="pending"))
        self.assertIn("no-store", reply.headers["Cache-Control"])
        self.assertEqual(self.client.post(
            path + "/decision", headers=reviewer, json=dict(data, decision="rejected")
        ).status_code, 200)
        self.queue = None
        for _ in range(2):
            self.assertEqual(self.client.get(url, headers=reviewer).json(),
                             dict(expected, status="rejected"))

    def test_review_request_confirmation(self):
        path = self.prefix + "/queue/reviews/request"
        data = dict(snapshot_id=str(self.queue.id), queue_id="AB123", action="retry")
        for token in ("reader", "other"):
            self.assertEqual(self.client.post(
                path, json=data, headers={"Authorization": "Bearer " + token}
            ).status_code, 403)
        for update in (dict(queue_id="AB123!"), dict(action="flush"), dict(decision="approved")):
            self.assertEqual(self.client.post(path, json={**data, **update}).status_code, 422)
        source = self.queue
        for keys in (("ab123", "AB123!"), ("bad id",)):
            self.queue = replace(source, deferred=keys)
            self.assertEqual(self.client.get(self.prefix + "/queue").status_code, 503)
            self.assertEqual(self.client.post(path, json=data).status_code, 503)
        self.queue = source
        for _ in range(2):
            receipt = self.client.post(path, json=data)
            self.assertEqual(receipt.status_code, 200)
            self.assertEqual(receipt.json(), dict(
                data, tenant_id=str(self.tenant), status="pending", dispatched=False,
            ))
        self.assertEqual(self.client.post(path, json=dict(data, action="delete")).status_code, 409)
        self.queue = replace(source, id=uuid4())
        self.assertEqual(self.client.post(path, json=data).status_code, 409)
        with self.sessions() as db:
            self.assertEqual(len(db.scalars(select(QueueReview)).all()), 1)

    def test_delivery_adapter(self):
        queue = DeliveryQueue(lambda *args: args)
        self.assertEqual(queue.queue_retry("AB123"), ("/queue/items/AB123", "POST"))
        self.assertEqual(queue.queue_delete("AB123"), ("/queue/items/AB123", "DELETE"))
        self.assertEqual(queue.queue_flush(), ("/queue/flush", "POST"))
        self.assertEqual(queue.queue_deferred(), ("/queue/deferred",))

    def test_dns(self):
        self.assertEqual(next_selector({"s1", "s3"}), "s2")
        with self.assertRaises(MailDNSReconcileError):
            next_selector({f"s{i}" for i in range(1, 100)})
        path = self.routes.replace("routing-preview", "dns-preview")
        result = self.client.get(path).json()
        self.assertFalse(result["published"])
        self.assertEqual(result["records"][2]["name"], "s1._domainkey.example.invalid")
        self.key = replace(self.key, domain_id=uuid4())
        self.assertEqual(self.client.get(path).status_code, 409)

    def test_sender(self):
        msg = {"from": "sender@example.invalid"}
        self.assertNotEqual(
            sender_identity(msg, tenant_id=self.tenant)[2],
            sender_identity(msg, tenant_id=self.other)[2],
        )
        args = dict(
            observations=20,
            authenticated=15,
            failures=0,
            suspicious_links=0,
            legitimate=0,
            phishing=0,
            bec=0,
            trusted_matches=0,
        )
        self.assertLess(
            _score(**dict(args, failures=5, phishing=2))[0], _score(**args)[0]
        )

    def test_imail_binding(self):
        url = self.create()
        key = UUID(url.split("/")[-1])
        self.assertEqual(
            active_identity(self.service, self.tenant, key).address,
            "sales@example.invalid",
        )
        self.assertIsNone(active_identity(self.service, self.other, key))
        self.assertIsNone(active_identity(self.service, self.tenant, uuid4()))
        self.domain = replace(self.domain, status="suspended")
        self.assertIsNone(active_identity(self.service, self.tenant, key))
        self.domain = replace(self.domain, status="verified")
        self.client.post(url + "/suspend")
        self.assertIsNone(active_identity(self.service, self.tenant, key))
