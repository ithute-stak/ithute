import unittest
from types import SimpleNamespace

from fastapi import HTTPException
from ithute_identity.policy import has_permission, select_provider, validate_local_session


class IdentityPolicy(unittest.TestCase):
    def test_existing_roles(self):
        self.assertTrue(has_permission("tenant_admin", "identity.manage"))
        self.assertFalse(has_permission("tenant_admin", "accounting.owner"))
        self.assertFalse(has_permission("owner", "identity.manage"))
        self.assertFalse(has_permission("auditor", "mail.manage"))

    def test_session_version_and_central_enforcement(self):
        user = SimpleNamespace(is_active=True, session_version=5, central_auth_enforced=False)
        self.assertIs(validate_local_session(user, 5), user)
        with self.assertRaises(HTTPException):
            validate_local_session(user, 4)
        user.central_auth_enforced = True
        with self.assertRaises(HTTPException) as raised:
            validate_local_session(user, 5)
        self.assertEqual(raised.exception.detail["code"], "CENTRAL_AUTH_REQUIRED")
        user.central_auth_enforced = False
        user.is_active = False
        with self.assertRaises(HTTPException):
            validate_local_session(user, 5)

    def test_no_provider_fallback(self):
        def choose(algorithm, enabled=True, local=False):
            return select_provider(algorithm, local_algorithm="HS256", local_only=local,
                                   central_enabled=lambda: enabled)

        self.assertEqual(choose("HS256"), "local")
        self.assertEqual(choose("RS256"), "central")
        for args in [("RS256", False), ("RS256", True, True), ("unknown",)]:
            with self.assertRaises(HTTPException):
                choose(*args)
