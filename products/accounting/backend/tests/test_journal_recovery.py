from dataclasses import replace
from unittest import TestCase
from unittest.mock import patch
from uuid import uuid4

from ithute_accounting.access.membership import Grant, Scope
from ithute_accounting.configuration.settings import load
from ithute_accounting.persistence import journal_recovery as recovery


class JournalEvidenceTests(TestCase):
    def setUp(self):
        company = load({}).catalog.companies[0]
        self.scope = Scope(
            company=company,
            subject="viewer",
            grant=Grant(company_id=company.id, role="viewer"),
        )
        self.approved = recovery.JournalReviewV1(company.id, 1, 2, "a" * 64)

    def test_private_and_strict_scope(self):
        self.assertNotIn(self.approved.digest, repr(self.approved))
        with patch.object(recovery, "connect") as connect:
            for change in (
                dict(company=uuid4()),
                dict(lines=1),
                dict(journals=True),
                dict(lines=501),
                dict(digest="invalid"),
                dict(lines=-2),
            ):
                with self.assertRaises(ValueError):
                    recovery.verify_journals(
                        None, self.scope, replace(self.approved, **change)
                    )
            connect.assert_not_called()

    def test_recheck_authority_before_loading(self):
        with patch.object(recovery, "connect") as connect, patch.object(
            recovery, "authorize", return_value=False
        ), patch.object(recovery, "_inventory") as inventory:
            with self.assertRaises(PermissionError):
                recovery.verify_journals(None, self.scope, self.approved)
            connect.assert_called_once_with(None, read_snapshot=True)
            inventory.assert_not_called()

    def test_equal_counts_cannot_hide_changes(self):
        with patch.object(recovery, "review_journals", return_value=self.approved):
            with self.assertRaisesRegex(ValueError, "differs"):
                recovery.verify_journals(
                    None, self.scope, replace(self.approved, digest="b" * 64)
                )
            self.assertEqual(
                recovery.verify_journals(None, self.scope, self.approved),
                {"journals": 1, "lines": 2},
            )
