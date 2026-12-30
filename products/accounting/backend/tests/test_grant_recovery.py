from unittest import TestCase
from unittest.mock import patch
from uuid import uuid4

from ithute_accounting.access.membership import Grant, Scope
from ithute_accounting.configuration.settings import load
from ithute_accounting.persistence import recovery


class RecoveryTests(TestCase):
    def setUp(self):
        company = load({}).catalog.companies[0]
        self.scope = Scope(
            company=company,
            subject="fixture",
            grant=Grant(company_id=company.id, role="viewer"),
        )

    def test_invalid_evidence_fails_before_connection(self):
        other = self.scope.model_copy(
            update={"grant": Grant(company_id=uuid4(), role="viewer")}
        )
        with patch.object(recovery, "connect") as connect:
            for captured, current in (
                ((), ()),
                ([self.scope], ()),
                ((self.scope, self.scope), ()),
                ((), (self.scope, self.scope)),
                ((other,), ()),
                ((), (self.scope.model_copy(update={"subject": "bad value"}),)),
            ):
                with self.assertRaises(ValueError):
                    recovery.verify_grants(
                        None, recovery.GrantReviewV1(captured, current)
                    )
            connect.assert_not_called()

    def test_removed_subject_cannot_retain_a_different_role(self):
        review = recovery.GrantReviewV1((self.scope,), ())
        self.assertNotIn("fixture", repr(review))
        with patch.object(recovery, "connect") as connect, patch.object(
            recovery, "authorize", return_value=False
        ):
            result = connect.return_value.__enter__.return_value.execute.return_value
            result.fetchall.return_value = [{"role": "admin"}]
            with self.assertRaisesRegex(ValueError, "requires review"):
                recovery.verify_grants(None, review)
            connect.assert_called_once_with(None, read_snapshot=True)
            result.fetchall.return_value = []
            self.assertEqual(
                recovery.verify_grants(None, review), dict(active=0, revoked=1)
            )

    def test_active_role_and_company_must_match(self):
        review = recovery.GrantReviewV1((), (self.scope,))
        with patch.object(recovery, "connect") as connect, patch.object(
            recovery, "authorize"
        ) as check:
            result = connect.return_value.__enter__.return_value.execute.return_value
            result.fetchall.return_value = [{"role": "viewer"}]
            check.return_value = False
            with self.assertRaisesRegex(ValueError, "requires review"):
                recovery.verify_grants(None, review)
            check.return_value = True
            self.assertEqual(
                recovery.verify_grants(None, review), dict(active=1, revoked=0)
            )
