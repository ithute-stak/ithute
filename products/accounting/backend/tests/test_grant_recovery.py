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

    def test_inventory_refuses_unlisted_or_missing_grants(self):
        active = recovery.GrantReviewV1((), (self.scope,))
        empty = recovery.GrantReviewV1((self.scope,), ())
        row = dict(
            company_id=self.scope.company.id, subject=self.scope.subject, role="viewer"
        )
        with patch.object(recovery, "connect") as connect, patch.object(
            recovery, "verify", return_value=len(recovery.revisions())
        ):
            db = connect.return_value.__enter__.return_value
            db.execute.return_value.fetchone.return_value = {"complete": True}
            for rows, approval in (
                ([row, row], active),
                ([dict(row, role="owner")], active),
                ([dict(row, company_id=uuid4())], active),
                ([dict(row, subject="unlisted")], active),
                ([row], empty),
                ([], active),
            ):
                db.execute.return_value.__iter__.return_value = rows
                with self.assertRaises(ValueError) as rejected:
                    recovery.verify_grant_inventory(None, approval)
                self.assertNotIn("fixture", str(rejected.exception))
            for rows, approval in (([row], active), ([], empty)):
                db.execute.return_value.__iter__.return_value = rows
                self.assertEqual(
                    recovery.verify_grant_inventory(None, approval),
                    {"active": len(rows)},
                )
            connect.assert_called_with(None, maintenance=True, read_snapshot=True)

    def test_inventory_requires_visibility_and_complete_migrations(self):
        review = recovery.GrantReviewV1((self.scope,), ())
        with patch.object(recovery, "connect") as connect, patch.object(
            recovery, "verify"
        ) as verify:
            with self.assertRaises(ValueError):
                recovery.verify_grant_inventory(None, recovery.GrantReviewV1((), ()))
            connect.assert_not_called()
            db = connect.return_value.__enter__.return_value
            verify.return_value = 0
            with self.assertRaisesRegex(ValueError, "migrations"):
                recovery.verify_grant_inventory(None, review)
            db.execute.assert_not_called()
            verify.return_value = len(recovery.revisions())
            db.execute.return_value.fetchone.return_value = {"complete": False}
            with self.assertRaisesRegex(ValueError, "visibility"):
                recovery.verify_grant_inventory(None, review)
            self.assertEqual(db.execute.call_count, 1)
