"""Extend the existing SQLite product API fixture; PostgreSQL is separate."""

from dataclasses import replace
from uuid import uuid4
from sqlalchemy import select

import test_workflows
import unittest
from ithute_hardware.storage import Audit, Equipment


class ReviewedRegistration(unittest.TestCase):
    setUp = test_workflows.Workflows.setUp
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
