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

        self.verify = verify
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

    def test_reviewed_mailbox_state_and_historical_receipt(self):
        from ithute_mail_operations.storage import Audit
        from ithute_mail_operations.desired_state import audit_id
        url = self.create()
        path = self.boxes + "/desired-state"
        preview = self.client.get(path + "/preview", params={"address": "SALES@example.invalid"})
        self.assertEqual(preview.status_code, 200)
        row = preview.json()
        self.assertEqual(row["mailbox_id"], url.rsplit("/", 1)[-1])
        self.assertEqual((row["status"], row["revision"], row["dispatched"]), ("active", 1, False))
        self.assertNotIn("password", preview.text)
        payload = dict(mailbox_id=row["mailbox_id"], request_id=row["request_id"],
                       expected_revision=row["revision"], status="suspended")
        receipt = dict(payload, tenant_id=str(self.tenant), revision=2, sync="pending", dispatched=False)
        lookup = url + "/desired-state/receipt/" + row["request_id"]
        self.assertEqual(self.client.get(lookup).status_code, 404)
        for invalid in (dict(payload, expected_revision=True), dict(payload, status="archived"),
                        dict(payload, unexpected=True), dict(payload, request_id=str(UUID(int=0)))):
            self.assertEqual(self.client.post(path, json=invalid).status_code, 422)
        self.assertEqual(self.client.post(path, json=payload).json(), receipt)
        self.assertEqual(self.client.get(lookup).json(), receipt)
        self.assertEqual(self.client.post(path, json=payload).json(), receipt)
        self.assertEqual(self.client.post(path, json=dict(payload, status="active")).status_code, 409)
        self.assertEqual(self.client.post(path, json=dict(payload, request_id=str(uuid4()))).status_code, 409)
        with self.sessions() as db:
            self.assertEqual(db.scalar(select(PendingSync)).revision, 2)
            event = db.get(Audit, audit_id(UUID(row["mailbox_id"]), UUID(row["request_id"])))
            self.assertEqual((event.action, event.resource), ("mailbox.desired-state.v1.suspended.1", row["mailbox_id"]))
            self.assertEqual(len(db.scalars(select(Audit)).all()), 2)
        self.assertEqual(self.client.get(lookup, headers={"Authorization": "Bearer reviewer"}).status_code, 404)
        self.assertEqual(self.client.get(lookup, headers={"Authorization": "Bearer reader"}).status_code, 403)
        self.assertEqual(self.client.post(path, json=payload, headers={"Authorization": "Bearer reader"}).status_code, 403)
        self.assertEqual(self.client.get(lookup, headers={"Authorization": "Bearer other"}).status_code, 403)
        self.assertEqual(self.client.get(lookup.replace(str(self.tenant), str(self.other)),
                                         headers={"Authorization": "Bearer other"}).status_code, 404)
        # Later legacy transitions must not misrepresent the historical receipt.
        self.assertEqual(self.client.post(url + "/restore").status_code, 200)
        self.assertEqual(self.client.get(url).json()["status"], "active")
        self.assertEqual(self.client.get(lookup).json(), receipt)
        self.assertEqual(self.client.post(path, json=payload).json(), receipt)
        with self.sessions() as db:
            self.assertEqual(db.scalar(select(PendingSync)).revision, 3)
            self.assertEqual(len(db.scalars(select(Audit)).all()), 3)

    def test_reviewed_state_rejects_incomplete_and_archived_history(self):
        url = self.create()
        path = self.boxes + "/desired-state"
        address = {"address": "sales@example.invalid"}
        review = self.client.get(path + "/preview", params=address).json()
        payload = dict(mailbox_id=review["mailbox_id"], request_id=review["request_id"],
                       expected_revision=review["revision"], status="suspended")
        with self.sessions.begin() as db:
            db.delete(db.scalar(select(PendingSync)))
        self.assertEqual(self.client.get(path + "/preview", params=address).status_code, 409)
        self.assertEqual(self.client.post(path, json=payload).status_code, 409)
        with self.sessions.begin() as db:
            self.assertEqual(db.scalar(select(Mailbox)).status.value, "active")
            db.add(PendingSync(mailbox_id=UUID(review["mailbox_id"]), revision=1, status="suspended"))
        self.assertEqual(self.client.post(path, json=payload).status_code, 409)
        with self.sessions.begin() as db:
            db.scalar(select(PendingSync)).status = "active"
        self.assertEqual(self.client.post(url + "/archive").status_code, 200)
        self.assertEqual(self.client.get(path + "/preview", params=address).status_code, 409)
        self.assertEqual(self.client.post(path, json=payload).status_code, 409)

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

    def test_adapter_absence_and_failure_keep_local_mailbox_state(self):
        url = self.create()
        original = self.client.get(url).json()
        def unavailable(*args):
            raise TimeoutError("synthetic provider unavailable")
        for provider in (None, unavailable):
            with TestClient(create_app(verify=self.verify, service=replace(self.service,
                            lookup=provider, package=provider, queue=provider, signing_key=provider))) as local:
                local.headers["Authorization"] = "Bearer owner"
                self.assertEqual(local.get(url).json(), original)
                for response in (local.get(self.routes), local.get(self.routes.replace("routing-preview", "dns-preview")),
                                 local.get(self.prefix+"/queue"),
                                 local.post(self.boxes, json=dict(self.data, local_part="another")),
                                 local.patch(url, json={"display_name":"Must not persist", "quota_bytes":6*1024**3})):
                    self.assertEqual(response.status_code, 503, response.text)
                    self.assertEqual(response.headers["cache-control"], "private, no-store")
                self.assertEqual(local.get(url).json(), original)
                self.assertEqual(local.get(self.boxes).json(), [original])
                self.assertEqual(local.get(url, headers={"Authorization":"Bearer other"}).status_code,403)
        with TestClient(create_app(verify=self.verify, service=replace(self.service,
                        lookup=None, package=None))) as local:
            local.headers["Authorization"] = "Bearer owner"
            self.assertIsNone(active_identity(replace(self.service, lookup=None), self.tenant, UUID(url.split("/")[-1])))
            suspended = local.post(url+"/suspend")
            self.assertEqual(suspended.status_code, 200)
            self.assertEqual(suspended.json(), dict(original, status="suspended"))
            self.assertEqual(local.post(url+"/restore").status_code, 503)
            self.assertEqual(local.get(url).json(), suspended.json())
        self.assertEqual(self.client.post(url+"/restore").json(), original)
        # Domain proof is still valid: a signing-key outage itself is a
        # transient 503 rather than an internal error or a fake DNS record.
        with TestClient(create_app(verify=self.verify, service=replace(self.service,
                        signing_key=unavailable))) as local:
            local.headers["Authorization"] = "Bearer owner"
            reply = local.get(self.routes.replace("routing-preview", "dns-preview"))
            self.assertEqual(reply.status_code, 503)
            self.assertEqual(reply.headers["cache-control"], "private, no-store")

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

    def test_pending_batch_reconciles_reused_queue_ids_once(self):
        from datetime import datetime, timedelta, timezone
        from sqlalchemy import event
        from ithute_mail_operations.storage import Audit

        path = self.prefix + "/queue/reviews"
        keys = tuple(f"{i:05X}" for i in range(32))
        self.queue = replace(self.queue, deferred=keys)
        reviewer = {"Authorization": "Bearer reviewer"}
        requested = datetime(2025, 1, 1, tzinfo=timezone.utc)
        actor = uuid4()
        with self.sessions.begin() as db:
            for key in keys:
                db.add(
                    QueueReview(
                        tenant_id=self.tenant,
                        actor=actor,
                        snapshot_id=self.queue.id,
                        queue_id=key,
                        action="retry",
                        created_at=requested,
                    )
                )
                db.add(
                    Audit(
                        tenant_id=self.tenant,
                        actor=actor,
                        resource=key,
                        action="queue.review.retry",
                        created_at=requested,
                    )
                )
            earlier = requested - timedelta(days=1)
            db.add(
                QueueReview(
                    tenant_id=self.tenant,
                    actor=actor,
                    snapshot_id=uuid4(),
                    queue_id=keys[0],
                    action="delete",
                    created_at=earlier,
                )
            )
            db.add(
                Audit(
                    tenant_id=self.tenant,
                    actor=actor,
                    resource=keys[0],
                    action="queue.review.delete",
                    created_at=earlier,
                )
            )
            db.add(
                Audit(
                    tenant_id=self.other,
                    actor=actor,
                    resource=keys[1],
                    action="queue.review.retry",
                    created_at=requested,
                )
            )
        with self.sessions() as db:
            engine = db.get_bind()
        queries = []

        def observe(conn, cursor, statement, params, context, many):
            queries.append(statement)

        event.listen(engine, "after_cursor_execute", observe)
        try:
            response = self.client.get(path, headers=reviewer)
        finally:
            event.remove(engine, "after_cursor_execute", observe)
        self.assertEqual(response.status_code, 200)
        self.assertEqual([row["queue_id"] for row in response.json()], list(keys))
        # Account, pending rows, creation evidence and decision history.
        self.assertLessEqual(len(queries), 4)
        with self.sessions.begin() as db:
            db.add(
                Audit(
                    tenant_id=self.tenant,
                    actor=actor,
                    resource=keys[-1],
                    action="queue.review.retry",
                    created_at=requested,
                )
            )
        self.assertEqual(self.client.get(path, headers=reviewer).status_code, 409)
        # An independent exact lookup must still work for the unaffected ID.
        url = path + f"/{self.queue.id}/{keys[0]}/retry/status"
        self.assertEqual(
            self.client.get(url, headers=reviewer).json()["status"], "pending"
        )

    def test_queue_conflicting_request_history_blocks_review_and_replay(self):
        from datetime import timedelta
        from ithute_mail_operations.storage import Audit

        path = self.prefix + "/queue/reviews"
        data = dict(snapshot_id=str(self.queue.id), queue_id="AB123", action="retry")
        reviewer = {"Authorization": "Bearer reviewer"}
        url = path + f"/{self.queue.id}/AB123/retry/status"
        self.assertEqual(
            self.client.post(path + "/request", json=data).status_code, 200
        )
        with self.sessions() as db:
            original = db.scalars(select(Audit)).one()
            audit_id = original.id
            fields = {
                k: getattr(original, k)
                for k in ("actor", "tenant_id", "resource", "created_at", "action")
            }

        def refuse():
            for response in (
                self.client.get(path, headers=reviewer),
                self.client.get(url, headers=reviewer),
                self.client.post(path, json=data),
                self.client.post(path + "/request", json=data),
                self.client.post(
                    path + "/decision",
                    json=dict(data, decision="approved"),
                    headers=reviewer,
                ),
            ):
                self.assertEqual(response.status_code, 409)
                self.assertNotIn(str(original.actor), response.text)
            with self.sessions() as db:
                self.assertNotIn("queue.approved", db.scalars(select(Audit.action)))

        for field, altered in (
            ("actor", uuid4()),
            ("tenant_id", self.other),
            ("resource", "CD456"),
            ("action", "queue.review.delete"),
            ("created_at", original.created_at - timedelta(seconds=1)),
        ):
            with self.subTest(field=field):
                with self.sessions.begin() as db:
                    setattr(db.get(Audit, audit_id), field, altered)
                refuse()
                with self.sessions.begin() as db:
                    setattr(db.get(Audit, audit_id), field, fields[field])
        for duplicate in (
            Audit(**fields),
            QueueReview(
                tenant_id=self.tenant,
                queue_id="AB123",
                snapshot_id=uuid4(),
                actor=uuid4(),
                action="delete",
                created_at=original.created_at,
            ),
            Audit(
                **{
                    **fields,
                    "action": "queue.unknown",
                    "resource": f"{self.queue.id}/AB123/retry",
                }
            ),
        ):
            with self.sessions.begin() as db:
                db.add(duplicate)
                db.flush()
                db.expunge(duplicate)
            refuse()
            with self.sessions.begin() as db:
                db.delete(duplicate)
        response = self.client.post(
            path + "/decision", headers=reviewer, json=dict(data, decision="rejected")
        )
        self.assertEqual(response.json(), dict(status="rejected", dispatched=False))
        with self.sessions.begin() as db:
            db.get(Audit, audit_id).actor = uuid4()
        refuse()

    def test_orphan_decision_prevents_new_request_and_leaves_no_partial_audit(self):
        from ithute_mail_operations.storage import Audit

        path = self.prefix + "/queue/reviews"
        data = dict(snapshot_id=str(self.queue.id), queue_id="AB123", action="retry")
        with self.sessions.begin() as db:
            db.add(
                Audit(
                    tenant_id=self.tenant,
                    actor=uuid4(),
                    action="queue.rejected",
                    resource=f"{self.queue.id}/AB123/retry",
                )
            )
        self.assertEqual(
            self.client.post(path + "/request", json=data).status_code, 409
        )
        with self.sessions() as db:
            self.assertIsNone(db.scalar(select(QueueReview)))
            self.assertEqual(list(db.scalars(select(Audit.action))), ["queue.rejected"])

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
