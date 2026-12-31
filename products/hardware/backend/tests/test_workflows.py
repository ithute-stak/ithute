from dataclasses import replace
from time import time
import unittest
from uuid import uuid4
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool
from ithute_shared import ProductSession
from ithute_hardware import create_app
from ithute_hardware.service import Hardware, Binding, VerifiedReading
from ithute_hardware.storage import Base, Account, Audit, Equipment


class Workflows(unittest.TestCase):
    def setUp(self):
        engine = create_engine(
            "sqlite://",
            connect_args={"check_same_thread": False},
            poolclass=StaticPool,
            execution_options={"schema_translate_map": {"hardware": None}},
        )
        self.addCleanup(engine.dispose)
        Base.metadata.create_all(engine)
        self.sessions = sessionmaker(engine)
        self.tenant, self.other, self.server, self.actor = [uuid4() for _ in range(4)]
        with self.sessions.begin() as db:
            db.add_all(Account(tenant_id=t) for t in (self.tenant, self.other))
        self.rights = {
            "platform.owner",
            "hardware.read",
            "hardware.manage",
            "hardware.collect",
        }

        async def verify(token):
            return ProductSession(
                "hardware",
                str(self.actor),
                token,
                frozenset(self.rights),
                int(time()) + 120,
            )

        self.verify = verify
        self.binding = Binding(self.tenant, self.server, "test")
        self.sample = VerifiedReading(
            self.tenant,
            self.server,
            str(self.server),
            uuid4().hex,
            int(time()) - 60,
            {
                "schema_version": 1,
                "thermal": {"zones_seen": 1, "max_celsius": 91},
                "memory": {"total_kb": 100, "available_kb": 40},
            },
        )
        service = Hardware(
            self.sessions, lambda *_: self.binding, lambda *_: self.sample
        )
        self.client = TestClient(create_app(verify=verify, service=service))
        self.addCleanup(self.client.close)
        self.base = f"/api/v1/hardware/tenants/{self.tenant}/equipment"
        self.client.headers["Authorization"] = f"Bearer {self.tenant}"
        self.registration = {"tag": "abc", "server_id": str(self.server)}
        response = self.client.post(self.base, json=self.registration)
        self.assertEqual(response.status_code, 201, response.text)
        self.item = self.base + "/" + response.json()["id"]
        self.collect = self.item + "/collect"

    def test_isolation(self):
        other = self.item.replace(str(self.tenant), str(self.other))
        self.assertEqual(self.client.get(other).status_code, 403)
        self.client.headers["Authorization"] = f"Bearer {self.other}"
        self.assertEqual(self.client.get(other).status_code, 404)
        self.assertEqual(self.client.post(other + "/collect").status_code, 404)
        self.assertEqual(
            self.client.post(
                other.rsplit("/", 1)[0], json=self.registration
            ).status_code,
            404,
        )

    def test_permissions(self):
        self.rights.remove("hardware.collect")
        self.assertEqual(self.client.post(self.collect).status_code, 403)
        self.rights.remove("platform.owner")
        self.assertEqual(self.client.get(self.item).status_code, 403)

    def test_reassigned_equipment_refuses_writes_but_keeps_history(self):
        valid = self.binding
        self.binding = replace(valid, name="Reassigned")
        self.assertEqual(self.client.post(self.item + "/retire").status_code, 409)
        self.assertEqual(self.client.post(self.collect).status_code, 409)
        self.binding = valid
        self.assertEqual(self.client.post(self.collect).status_code, 200)
        detail = self.client.get(self.item).json()
        (incident,) = detail["incidents"]
        url = self.item + "/incidents/" + incident["id"]
        until = int(time()) + 300
        window = dict(
            equipment_id=detail["id"],
            server_id=detail["server_id"],
            tag=detail["tag"],
            previous=None,
            until=until,
        )
        for self.binding, code in (
            (replace(valid, tenant_id=self.other), 404),
            (replace(valid, server_id=uuid4()), 404),
            (replace(valid, name="Reassigned"), 409),
            (None, 404),
        ):
            for reply in (
                self.client.post(url + "/acknowledge"),
                self.client.put(self.item + "/maintenance", json={"until": until}),
                self.client.post(self.base + "/maintenance", json=window),
                self.client.post(self.collect),
            ):
                self.assertEqual(reply.status_code, code)
            self.assertEqual(self.client.get(self.item).json(), detail)
            self.assertEqual(self.client.get(url + "/status").json()["status"], "open")
        with self.sessions() as db:
            self.assertEqual(
                sorted(db.scalars(select(Audit.action))), ["collect", "register"]
            )
        self.binding = valid
        self.assertEqual(self.client.post(url + "/acknowledge").status_code, 200)

    def test_reassignment_during_observation_discards_the_sample(self):
        original = self.binding
        requests = []

        def observe(*args):
            requests.append(args)
            self.binding = replace(original, name="Reassigned")
            return self.sample

        service = Hardware(self.sessions, lambda *_: self.binding, observe)
        with TestClient(
            create_app(verify=self.verify, service=service),
            headers={"Authorization": f"Bearer {self.tenant}"},
        ) as client:
            self.assertEqual(client.post(self.collect).status_code, 409)
            self.assertEqual(client.post(self.collect).status_code, 409)
        self.assertEqual(requests, [(self.tenant, self.server)])
        before = self.client.get(self.item).json()
        self.assertEqual(before["readings"], [])
        self.assertEqual(before["incidents"], [])
        with self.sessions() as db:
            self.assertEqual(list(db.scalars(select(Audit.action))), ["register"])
        self.binding = original
        self.assertEqual(self.client.post(self.collect).status_code, 200)

    def test_bad_evidence(self):
        original = self.sample
        for changes, status in [
            ({"agent_id": "invalid"}, 403),
            ({"tenant_id": self.other}, 403),
            ({"server_id": self.other}, 403),
            ({"nonce": "invalid"}, 422),
            ({"issued": int(time()) + 601}, 409),
            ({"issued": 0}, 409),
            ({"payload": {}}, 422),
            ({"payload": {"x": float("nan")}}, 422),
        ]:
            self.sample = replace(original, **changes)
            self.assertEqual(
                self.client.post(self.collect).status_code, status, changes
            )
        self.assertEqual(self.client.get(self.item).json()["readings"], [])
        with self.sessions() as db:
            self.assertEqual(list(db.scalars(select(Audit.action))), ["register"])

    def test_incident_review_permissions_and_stale_snapshot(self):
        path = self.base.removesuffix("/equipment") + "/incident-review"

        def review():
            return self.client.get(path, params={"tag": "ABC"})

        self.assertEqual(review().status_code, 409)
        self.assertEqual(self.client.post(self.collect).status_code, 200)
        pending = review().json()
        self.assertEqual(pending["severity"], "critical")
        self.assertEqual(pending["revision"], 2)
        self.assertNotIn("payload", pending)
        for right in ("hardware.manage", "hardware.read", "platform.owner"):
            self.rights.remove(right)
            self.assertEqual(self.client.post(path, json=pending).status_code, 403)
            if right != "hardware.manage":
                self.assertEqual(review().status_code, 403)
            self.rights.add(right)
        self.assertEqual(
            self.client.post(
                path, json=pending | {"tenant_id": str(self.other)}
            ).status_code,
            403,
        )
        self.assertEqual(
            self.client.post(
                path.replace(str(self.tenant), str(self.other)), json=pending
            ).status_code,
            403,
        )
        self.assertEqual(
            self.client.post(path, json=pending | {"revision": True}).status_code, 422
        )
        for field, value in (
            ("incident_id", str(uuid4())),
            ("server_id", str(uuid4())),
            ("equipment_id", str(uuid4())),
            ("summary", "different"),
            ("severity", "high"),
            ("opened", pending["opened"] + 1),
        ):
            self.assertEqual(
                self.client.post(path, json=pending | {field: value}).status_code, 409
            )
        # The visible deadline returns to its original value. A stale review still fails.
        for deadline in (int(time()) + 300, None):
            self.assertEqual(
                self.client.put(
                    self.item + "/maintenance", json={"until": deadline}
                ).status_code,
                200,
            )
        self.assertEqual(self.client.post(path, json=pending).status_code, 409)
        fresh = review().json()
        self.assertEqual(fresh["revision"], 4)
        self.binding = replace(self.binding, name="Reassigned")
        self.assertEqual(self.client.post(path, json=fresh).status_code, 409)
        self.binding = replace(self.binding, name="test")
        receipt = self.client.post(path, json=fresh)
        self.assertEqual(receipt.status_code, 200)
        with self.sessions() as db:
            event = db.scalars(select(Audit).filter_by(action="acknowledge")).one()
            self.assertEqual(str(event.reference), fresh["incident_id"])
            self.assertEqual(event.actor, self.actor)
            self.assertEqual(
                receipt.json(), fresh | dict(acknowledged=True, audit_id=str(event.id))
            )
        self.assertEqual(review().status_code, 409)
        self.assertEqual(self.client.post(path, json=fresh).status_code, 409)
        (incident,) = self.client.get(self.item).json()["incidents"]
        self.assertEqual(incident["acknowledged_by"], str(self.actor))
        self.assertIsNone(incident["resolved"])

    def test_incident_review_refuses_ambiguous_or_resolved_alerts(self):
        from ithute_hardware.storage import Incident

        path = self.base.removesuffix("/equipment") + "/incident-review"
        self.assertEqual(self.client.post(self.collect).status_code, 200)
        payload = self.client.get(path, params={"tag": "ABC"}).json()
        with self.sessions.begin() as db:
            original = db.scalars(select(Incident)).one()
            db.add(
                Incident(
                    equipment_id=original.equipment_id,
                    opened=original.opened + 1,
                    severity="high",
                    summary="Conflicting",
                    suppressed=False,
                )
            )
        self.assertEqual(self.client.post(path, json=payload).status_code, 409)
        with self.sessions.begin() as db:
            for row in db.scalars(select(Incident)):
                row.resolved = row.opened + 2
        self.assertEqual(self.client.post(path, json=payload).status_code, 409)
        with self.sessions() as db:
            self.assertIsNone(db.scalar(select(Audit).filter_by(action="acknowledge")))

    def test_review_needs_current_read_entitlement(self):
        from unittest.mock import Mock

        retirement = self.base.removesuffix("/equipment") + "/retirement"
        incident = self.base.removesuffix("/equipment") + "/incident-review"
        previous = self.client.get(retirement, params={"tag": "ABC"}).json()
        # Exercise the public access boundary. The PostgreSQL regression runs
        # the same two denials against the installed product licence policy.
        policy = Mock()
        policy.permits.side_effect = lambda tenant, right: (
            tenant == str(self.tenant) and right != "hardware.read"
        )
        self.client.app.state.access.licenses = policy
        self.assertEqual(self.client.get(retirement, params={"tag":"ABC"}).status_code, 403)
        self.assertEqual(self.client.post(retirement, json=previous).status_code, 403)
        self.assertEqual(self.client.post(self.collect).status_code, 200)
        with self.sessions() as db:
            from ithute_hardware.storage import Incident
            alert = db.scalars(select(Incident)).one()
            preview = dict(previous, incident_id=str(alert.id), opened=alert.opened,
                           severity=alert.severity, summary=alert.summary, maintenance_until=None,
                           revision=2)
        self.assertEqual(self.client.post(incident, json=preview).status_code, 403)
        with self.sessions() as db:
            self.assertEqual(sorted(db.scalars(select(Audit.action))), ["collect", "register"])

    def test_stored_incident_status_is_scoped_and_audited(self):
        self.assertEqual(self.client.post(self.collect).status_code, 200)
        review = self.base.removesuffix("/equipment") + "/incident-review"
        item = self.client.get(review, params={"tag":"ABC"}).json()
        path = self.item + "/incidents/" + item["incident_id"] + "/status"
        expected = {k:item[k] for k in ("tenant_id", "equipment_id", "server_id", "incident_id",
                                       "opened", "severity", "tag", "revision")}
        response = self.client.get(path)
        self.assertEqual(response.status_code, 200)
        self.assertIn("no-store", response.headers["cache-control"])
        self.assertEqual(response.json(), dict(expected, status="open", resolved=None))
        self.assertEqual(self.client.post(review, json=item).status_code, 200)
        self.rights.remove("hardware.manage")
        for right in ("hardware.read", "platform.owner"):
            self.rights.remove(right)
            self.assertEqual(self.client.get(path).status_code, 403)
            self.rights.add(right)
        self.assertEqual(self.client.get(path.replace(str(self.tenant),str(self.other)),
            headers={"Authorization": f"Bearer {self.other}"}).status_code, 404)
        for field in ("incident_id", "equipment_id"):
            self.assertEqual(self.client.get(path.replace(item[field], str(uuid4()))).status_code, 404)
        self.assertEqual(self.client.get(path).json(),
                         dict(expected, revision=3, status="acknowledged", resolved=None))
        with self.sessions.begin() as db:
            event = db.scalars(select(Audit).filter_by(action="acknowledge")).one()
            event.actor = uuid4()
        self.assertEqual(self.client.get(path).status_code, 409)

    def test_stored_status_requires_fresh_review_after_a_severity_change(self):
        from unittest.mock import patch

        review = self.base.removesuffix("/equipment") + "/incident-review"
        self.assertEqual(self.client.post(self.collect).status_code, 200)
        initial = self.client.get(review, params={"tag": "ABC"}).json()
        path = self.item + "/incidents/" + initial["incident_id"] + "/status"
        self.assertEqual(self.client.post(review, json=initial).status_code, 200)
        self.sample = replace(
            self.sample, issued=self.sample.issued + 1, nonce=uuid4().hex,
            payload={**self.sample.payload, "thermal": {"zones_seen": 0}},
        )
        with patch("ithute_hardware.service.predict_hardware_drift", return_value={"state":"high"}):
            self.assertEqual(self.client.post(self.collect).status_code, 200)
        state = self.client.get(path).json()
        self.assertEqual((state["status"], state["severity"], state["revision"]), ("open", "high", 4))
        self.assertEqual(self.client.post(review, json=initial).status_code, 409)
        updated = self.client.get(review, params={"tag": "ABC"}).json()
        self.assertEqual(updated["incident_id"], initial["incident_id"])
        self.assertEqual(self.client.post(review, json=updated).status_code, 200)
        self.assertEqual(self.client.get(path).json(), dict(state, status="acknowledged", revision=5))
        self.sample = replace(self.sample, issued=self.sample.issued + 1, nonce=uuid4().hex)
        self.assertEqual(self.client.post(self.collect).status_code, 200)
        self.assertEqual(self.client.get(path).json(),
                         dict(state, status="resolved", revision=6, resolved=self.sample.issued))

    def test_lifecycle(self):
        self.assertEqual(
            self.client.post(self.base, json=self.registration).status_code, 409
        )
        self.assertEqual(
            self.client.put(
                self.item + "/maintenance", json={"until": int(time()) + 100}
            ).status_code,
            200,
        )
        result = self.client.post(self.collect)
        self.assertEqual(result.json()["health"]["status"], "critical")
        self.assertNotIn("payload", result.json())
        self.sample = replace(self.sample, issued=self.sample.issued + 1)
        self.assertEqual(self.client.post(self.collect).status_code, 409)
        self.sample = replace(self.sample, nonce=uuid4().hex)
        self.assertEqual(self.client.post(self.collect).status_code, 200)
        (incident,) = self.client.get(self.item).json()["incidents"]
        self.assertTrue(incident["suppressed"])
        ack = self.item + "/incidents/" + incident["id"] + "/acknowledge"
        self.assertEqual(self.client.post(ack).status_code, 200)
        self.assertEqual(self.client.post(ack).status_code, 409)
        self.assertEqual(self.client.post(self.item + "/retire").status_code, 409)
        self.sample = replace(
            self.sample,
            nonce=uuid4().hex,
            issued=self.sample.issued + 1,
            payload={**self.sample.payload, "thermal": {"zones_seen": 0}},
        )
        self.assertEqual(
            self.client.post(self.collect).json()["health"]["status"], "healthy"
        )
        self.assertEqual(self.client.post(self.item + "/retire").status_code, 200)
        self.assertEqual(self.client.post(self.collect).status_code, 409)
        detail = self.client.get(self.item).json()
        self.assertEqual(len(detail["readings"]), 3)
        self.assertEqual(detail["incidents"][0]["resolved"], self.sample.issued)
        self.assertTrue(detail["retired"])

    def test_checked_maintenance_deadline_and_expiry(self):
        from unittest.mock import patch

        path = self.base + "/maintenance"
        row = self.client.get(self.item).json()
        self.assertEqual(self.client.post(self.collect).status_code, 200)
        deadline = int(time()) + 300
        change = dict(
            equipment_id=row["id"],
            server_id=row["server_id"],
            tag=row["tag"],
            previous=None,
            until=deadline,
        )

        def suppressed():
            (incident,) = self.client.get(self.item).json()["incidents"]
            self.assertIsNone(incident["resolved"])
            return incident["suppressed"]

        self.assertFalse(suppressed())
        for values, code in [
            ({"tag": "OTHER"}, 409),
            ({"server_id": str(uuid4())}, 409),
            ({"previous": deadline}, 409),
            ({"until": False}, 422),
            ({"until": 0}, 422),
            ({"until": 2147483648}, 422),
            ({"until": None}, 409),
        ]:
            self.assertEqual(
                self.client.post(path, json=change | values).status_code, code
            )
        self.rights.remove("hardware.manage")
        self.assertEqual(self.client.post(path, json=change).status_code, 403)
        self.rights.add("hardware.manage")
        response = self.client.post(
            path.replace(str(self.tenant), str(self.other)),
            headers={"Authorization": f"Bearer {self.other}"},
            json=change,
        )
        self.assertEqual(response.status_code, 404)
        self.assertEqual(self.client.post(path, json=change).status_code, 200)
        self.assertEqual(self.client.post(path, json=change).status_code, 409)
        self.assertTrue(suppressed())
        with patch("ithute_hardware.api.time", return_value=deadline):
            self.assertFalse(suppressed())
        self.assertEqual(
            self.client.post(
                path, json=change | dict(previous=deadline, until=None)
            ).status_code,
            200,
        )
        self.assertFalse(suppressed())
        with self.sessions() as db:
            self.assertEqual(
                list(db.scalars(select(Audit.action))).count("maintenance"), 2
            )

    def test_reviewed_maintenance_cannot_reuse_a_superseded_deadline(self):
        path = self.base.removesuffix("/equipment") + "/maintenance-review"
        response = self.client.get(path, params={"tag": "ABC"})
        self.assertEqual(response.status_code, 200)
        self.assertIn("no-store", response.headers["cache-control"])
        preview = response.json()
        self.assertEqual(preview["revision"], 1)
        self.assertIsNone(preview["previous"])
        deadline = int(time()) + 600
        change = dict(preview, until=deadline)
        for fields, expected in [
            (dict(revision=True), 422), (dict(revision=0), 422),
            (dict(until=True), 422), (dict(until=0), 422),
            (dict(until=None), 409), (dict(previous=deadline), 409),
            (dict(name="Other"), 409), (dict(server_id=str(uuid4())), 409),
            (dict(equipment_id=str(uuid4())), 409),
            (dict(tenant_id=str(self.other)), 403),
        ]:
            self.assertEqual(self.client.post(path, json=change | fields).status_code, expected)
        for permission in ("platform.owner", "hardware.manage", "hardware.read"):
            self.rights.remove(permission)
            self.assertEqual(self.client.post(path, json=change).status_code, 403)
            self.rights.add(permission)
        with self.sessions() as db:
            self.assertEqual(list(db.scalars(select(Audit.action))), ["register"])
        # The old value alone cannot distinguish this sequence from no change.
        for value in (deadline, None):
            self.assertEqual(self.client.put(self.item + "/maintenance", json={"until": value}).status_code, 200)
        self.assertEqual(self.client.post(path, json=change).status_code, 409)
        current = self.client.get(path, params={"tag": "ABC"}).json()
        self.assertEqual(current, dict(preview, revision=3))
        update = dict(current, until=deadline)
        result = self.client.post(path, json=update)
        self.assertEqual(result.status_code, 200)
        self.assertEqual(self.client.post(path, json=update).status_code, 409)
        with self.sessions() as db:
            events = list(db.scalars(select(Audit).filter_by(action="maintenance")))
            self.assertEqual(len(events), 3)
            self.assertIn(result.json()["audit_id"], {str(e.id) for e in events})
        self.assertEqual(result.json(), update | {"audit_id": result.json()["audit_id"]})
        current = self.client.get(path, params={"tag": "ABC"}).json()
        self.assertEqual(current, dict(preview, revision=4, previous=deadline))
        self.assertEqual(self.client.post(self.collect).status_code, 200)
        self.assertEqual(self.client.post(path, json=dict(current, until=None)).status_code, 409)
        self.assertEqual(self.client.get(self.item).json()["maintenance_until"], deadline)

    def test_reviewed_retirement_is_scoped_and_audited(self):
        path = self.base.removesuffix("/equipment") + "/retirement"
        preview = self.client.get(path, params={"tag": "ABC"})
        self.assertEqual(preview.status_code, 200, preview.text)
        self.assertIn("no-store", preview.headers["cache-control"])
        change = preview.json()
        self.assertEqual(change["revision"], 1)
        other = path.replace(str(self.tenant), str(self.other))
        headers = {"Authorization": f"Bearer {self.other}"}
        self.assertEqual(
            self.client.get(other + "?tag=ABC", headers=headers).status_code, 404
        )
        self.assertEqual(
            self.client.post(other, json=change, headers=headers).status_code, 403
        )
        for permission in ("platform.owner", "hardware.manage"):
            self.rights.remove(permission)
            self.assertEqual(self.client.post(path, json=change).status_code, 403)
            self.rights.add(permission)
        self.rights.remove("hardware.read")
        self.assertEqual(self.client.get(path + "?tag=ABC").status_code, 403)
        self.assertEqual(self.client.post(path, json=change).status_code, 403)
        self.rights.add("hardware.read")
        for fields, expected in [
            (dict(equipment_id=str(uuid4())), 409),
            (dict(server_id=str(uuid4())), 409),
            (dict(tenant_id=str(self.other)), 403),
            (dict(tag="UNKNOWN"), 404),
            (dict(name="Other"), 409),
            (dict(revision=True), 422),
            (dict(revision=0), 422),
            (dict(revision=2), 409),
            (dict(actor=str(uuid4())), 422),
        ]:
            self.assertEqual(
                self.client.post(path, json=change | fields).status_code, expected
            )
        original = self.binding
        for self.binding, status in [
            (replace(original, tenant_id=self.other), 404),
            (replace(original, server_id=uuid4()), 404),
            (replace(original, name="Renamed"), 409),
        ]:
            self.assertEqual(self.client.post(path, json=change).status_code, status)
        self.binding = original
        self.assertFalse(self.client.get(self.item).json()["retired"])
        receipt = self.client.post(path, json=change).json()
        audit_id = receipt.pop("audit_id")
        self.assertEqual(receipt, change | {"retired": True})
        self.assertEqual(self.client.post(path, json=change).status_code, 409)
        self.assertEqual(self.client.post(self.item + "/retire").status_code, 409)
        self.assertEqual(self.client.post(self.collect).status_code, 409)
        with self.sessions() as db:
            event = db.scalars(select(Audit).filter_by(action="retire")).one()
            self.assertEqual(str(event.id), audit_id)
            self.assertEqual(event.actor, self.actor)
            self.assertEqual(str(event.reference), change["equipment_id"])

    def test_retirement_blocks_open_incidents_and_intervening_activity(self):
        path = self.base.removesuffix("/equipment") + "/retirement"
        lookup = path + "?tag=ABC"
        before = self.client.get(lookup).json()
        for until in [int(time()) + 600, None]:
            self.assertEqual(
                self.client.put(
                    self.item + "/maintenance", json={"until": until}
                ).status_code,
                200,
            )
            self.assertEqual(self.client.post(path, json=before).status_code, 409)
            if until:
                self.assertEqual(self.client.get(lookup).status_code, 409)
        current = self.client.get(lookup).json()
        self.assertEqual(current["revision"], 3)
        self.assertEqual(self.client.post(self.collect).status_code, 200)
        self.assertEqual(self.client.get(lookup).status_code, 409)
        self.assertEqual(
            self.client.post(path, json=current | {"revision": 4}).status_code, 409
        )
        self.assertFalse(self.client.get(self.item).json()["retired"])

    def test_retirement_status_without_directory_is_private_and_read_only(self):
        review = self.base.removesuffix("/equipment") + "/retirement"
        proposal = self.client.get(review, params={"tag": "ABC"}).json()
        path = self.item + "/retirement/status"
        self.assertEqual(self.client.get(path).json(), proposal | dict(retired=False, audit_id=None))
        receipt = self.client.post(review, json=proposal).json()
        self.binding = None
        self.rights.remove("hardware.manage")
        for _ in range(2):
            response = self.client.get(path)
            self.assertEqual(response.status_code, 200)
            self.assertIn("no-store", response.headers["cache-control"])
            self.assertEqual(response.json(), receipt | dict(revision=2))
        with self.sessions() as db:
            self.assertEqual(sorted(db.scalars(select(Audit.action))), ["register", "retire"])
        for right in ("hardware.read", "platform.owner"):
            self.rights.remove(right)
            self.assertEqual(self.client.get(path).status_code, 403)
            self.rights.add(right)
        other = path.replace(str(self.tenant), str(self.other))
        self.assertEqual(self.client.get(other).status_code, 403)
        self.assertEqual(self.client.get(other, headers={"Authorization": f"Bearer {self.other}"}).status_code, 404)
        self.assertEqual(self.client.get(path.replace(proposal["equipment_id"], str(uuid4()))).status_code, 404)

    def test_retirement_status_rejects_inconsistent_receipts(self):
        from uuid import UUID
        from datetime import timedelta
        from ithute_hardware.storage import Equipment, Incident

        path = self.item + "/retirement/status"
        self.assertEqual(self.client.post(self.item + "/retire").status_code, 200)
        with self.sessions() as db:
            register = db.scalars(select(Audit).filter_by(action="register")).one()
            retire = db.scalars(select(Audit).filter_by(action="retire")).one()
            key = register.equipment_id
            extra = dict(equipment_id=key, reference=key, actor=self.actor)
            changes = [
                Audit.__table__.delete().where(Audit.id == register.id),
                Audit.__table__.delete().where(Audit.id == retire.id),
                Audit.__table__.insert().values(**extra, action="register"),
                Audit.__table__.insert().values(**extra, action="retire"),
                Audit.__table__.update().where(Audit.id == retire.id).values(reference=uuid4()),
                Audit.__table__.update().where(Audit.id == register.id).values(reference=uuid4()),
                Audit.__table__.update().where(Audit.id == retire.id).values(actor=UUID(int=0)),
                Audit.__table__.update().where(Audit.id == retire.id).values(
                    created_at=register.created_at - timedelta(seconds=1)
                ),
                Equipment.__table__.update().values(retired=False),
                Incident.__table__.insert().values(
                    equipment_id=key, opened=1, severity="critical", summary="fixture", suppressed=False
                ),
            ]
        # StaticPool shares the fixture connection with the client. Roll back
        # each mutation and verify that the original history is readable again.
        for change in changes:
            with self.subTest(change=str(change)):
                with self.sessions() as db:
                    db.execute(change)
                    db.flush()
                    result = self.client.get(path)
                    self.assertEqual(result.status_code, 409)
                    self.assertIn("no-store", result.headers["cache-control"])
                self.assertEqual(self.client.get(path).status_code, 200)

    def setup_review(self):
        self.path = self.base.removesuffix("/equipment") + "/registration-review"
        self.binding = replace(self.binding, server_id=uuid4(), name="Reviewed station")
        self.query = {"server_id": str(self.binding.server_id), "tag": "REVIEWED"}
        response = self.client.get(self.path, params=self.query)
        self.assertEqual(response.status_code, 200, response.text)
        preview = response.json()
        self.assertEqual(preview["name"], "Reviewed station")
        return preview

    def test_reviewed_registration_exact_replay_outage_and_actor(self):
        pending = self.setup_review()
        self.assertEqual(self.client.get(self.path + "/receipt", params=self.query).status_code, 404)
        with self.sessions() as db:
            self.assertEqual(len(db.scalars(select(Equipment)).all()), 1)
        for right in ("hardware.read", "hardware.manage", "platform.owner"):
            self.rights.remove(right)
            self.assertEqual(self.client.post(self.path, json=pending).status_code, 403)
            self.rights.add(right)
        self.assertEqual(self.client.post(self.path, json=pending | {
            "tenant_id": str(self.other),
        }).status_code, 403)
        for field, value in (("name", "Changed"), ("tag", "OTHER"),
                             ("server_id", str(uuid4())), ("equipment_id", str(uuid4()))):
            self.assertEqual(self.client.post(self.path, json=pending | {
                field: value,
            }).status_code, 409)
        self.binding = replace(self.binding, name="Changed")
        self.assertEqual(self.client.post(self.path, json=pending).status_code, 409)
        self.binding = replace(self.binding, name="Reviewed station")
        saved = self.client.post(self.path, json=pending)
        self.assertEqual(saved.status_code, 200, saved.text)
        expected = saved.json()
        self.assertEqual({k: expected[k] for k in pending}, pending)
        self.assertIs(expected["registered"], True)
        self.binding = None
        for _ in range(2):
            self.assertEqual(self.client.post(self.path, json=pending).json(), expected)
            self.assertEqual(self.client.get(self.path + "/receipt", params=self.query).json(), expected)
        self.assertEqual(self.client.get(self.path, params=self.query).status_code, 409)
        self.assertEqual(self.client.get(self.path.replace(str(self.tenant), str(self.other))
                                        + "/receipt", params=self.query).status_code, 403)
        legacy = {"server_id": str(self.server), "tag": "ABC"}
        self.assertEqual(self.client.get(self.path + "/receipt", params=legacy).status_code, 404)
        original = self.actor
        self.actor = uuid4()
        self.assertEqual(self.client.get(self.path + "/receipt", params=self.query).status_code, 404)
        self.assertEqual(self.client.post(self.path, json=pending).status_code, 409)
        self.actor = original
        with self.sessions() as db:
            self.assertEqual(len(db.scalars(select(Equipment)).all()), 2)
            audit = db.scalars(select(Audit).where(Audit.equipment_id == pending_id(pending))).one()
            self.assertEqual(str(audit.id), expected["audit_id"])
            self.assertEqual(audit.action, "register")
        with self.sessions.begin() as db:
            db.add(Audit(equipment_id=pending_id(pending), actor=self.actor,
                         action="register", reference=pending_id(pending)))
        self.assertEqual(self.client.get(self.path + "/receipt", params=self.query).status_code, 409)
        self.assertEqual(self.client.post(self.path, json=pending).status_code, 409)

    def test_registration_bindings_conflicts_and_read_only_preview(self):
        pending = self.setup_review()
        valid = self.binding
        for binding in (None, replace(valid, tenant_id=self.other), replace(valid, server_id=uuid4())):
            self.binding = binding
            self.assertEqual(self.client.post(self.path, json=pending).status_code, 404)
        self.binding = valid
        self.assertEqual(self.client.get(self.path, params=self.query | {"tag": "ABC"}).status_code, 409)
        self.assertEqual(self.client.get(self.path, params=self.query | {
            "server_id": str(self.server),
        }).status_code, 409)
        self.assertEqual(self.client.get(self.path, params=self.query | {"tag": "bad tag"}).status_code, 422)
        with self.sessions() as db:
            self.assertEqual(len(db.scalars(select(Equipment)).all()), 1)
            self.assertEqual(len(db.scalars(select(Audit)).all()), 1)


def pending_id(pending):
    from uuid import UUID
    return UUID(pending["equipment_id"])
