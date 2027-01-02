"""Explicit unlink and trusted issuer logout never change an unrelated local grant."""

from time import time
from types import SimpleNamespace
from unittest import TestCase
from uuid import uuid4

from sqlalchemy import create_engine, select

from ithute_shared.login import ProductLogin, fingerprint
from ithute_shared.login.storage import deployment, metadata, sessions


class IdentityLogoutTests(TestCase):
    issuer = "https://identity.example"

    def setUp(self):
        self.engine = create_engine(
            "sqlite://",
            execution_options={"schema_translate_map": {"product_login": None}},
        )
        self.addCleanup(self.engine.dispose)
        metadata.create_all(self.engine)
        with self.engine.begin() as db:
            db.execute(deployment.insert().values(product="billing"))
        self.login = ProductLogin(
            "billing", self.engine, identity=SimpleNamespace(issuer=self.issuer)
        )
        self.password = uuid4().hex
        for tenant in ("first", "second"):
            self.login.provision(
                tenant,
                "local",
                "test",
                ["billing.read"],
                external_id="external",
                password=self.password if tenant == "first" else None,
            )

    def pending(self, tenant):
        return self.login.federated(tenant, self.issuer, "external", int(time()) + 300)

    def stored(self):
        with self.engine.connect() as db:
            return set(db.scalars(select(sessions.c.fingerprint)))

    def test_issuer_revocation_preserves_password_and_other_tenant(self):
        local = self.login.local("first", "test", self.password)["token"]
        other = self.pending("second")["token"]
        linked = [self.pending("first")["token"] for _ in range(2)]
        grant = self.login.resolve(local)
        self.assertEqual(len(self.stored()), 4)
        self.assertFalse(self.login.revoke_federated("first", "unknown", "external"))
        self.assertFalse(self.login.revoke_federated("first", self.issuer, "unknown"))
        self.assertEqual(len(self.stored()), 4)
        self.assertTrue(self.login.revoke_federated("first", self.issuer, "external"))
        self.assertFalse(self.login.revoke_federated("first", self.issuer, "external"))
        self.assertEqual(self.stored(), {fingerprint(local), fingerprint(other)})
        for token in linked:
            self.assertNotIn(fingerprint(token), self.stored())
        self.assertEqual(self.login.resolve(local), grant)
        self.assertIsNotNone(self.pending("first"))

    def test_unlink_requires_matching_subject_and_independent_login(self):
        other = self.pending("second")["token"]
        self.pending("first")
        self.assertFalse(
            self.login.unlink_identity("first", "changed", self.issuer, "external")
        )
        with self.assertRaises(ValueError):
            self.login.unlink_identity("second", "local", self.issuer, "external")
        self.assertEqual(len(self.stored()), 2)
        self.assertTrue(
            self.login.unlink_identity("first", "local", self.issuer, "external")
        )
        self.assertEqual(self.stored(), {fingerprint(other)})
        self.assertIsNone(self.pending("first"))
        self.assertIsNotNone(self.pending("second"))
        local = self.login.local("first", "test", self.password)["token"]
        grant = self.login.resolve(local)
        self.assertEqual(grant.subject, "local")
        self.assertEqual(grant.permissions, frozenset({"billing.read"}))
