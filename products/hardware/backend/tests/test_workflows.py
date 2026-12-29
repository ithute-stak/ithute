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
from ithute_hardware.storage import Base, Account, Audit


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
