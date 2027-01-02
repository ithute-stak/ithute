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

    def test_portfolio_requires_unique_reviewed_companies(self):
        item = recovery.CompanyBooksV1(self.scope.company, self.approved)
        self.assertNotIn(self.scope.company.name, repr(item))
        with patch.object(recovery, "connect") as connect:
            for bad in (
                (),
                [item],
                (item, item),
                (replace(item, history=replace(self.approved, company=uuid4())),),
            ):
                with self.assertRaises(ValueError):
                    recovery.verify_journal_portfolio(None, bad)
            connect.assert_not_called()
        with patch.object(recovery, "review_journal_portfolio", return_value=(item,)):
            self.assertEqual(
                recovery.verify_journal_portfolio(None, (item,)),
                dict(companies=1, journals=1, lines=2),
            )
            with self.assertRaisesRegex(ValueError, "differs"):
                recovery.verify_journal_portfolio(
                    None,
                    (
                        replace(
                            item,
                            company=item.company.model_copy(
                                update={"name": "Renamed fixture"}
                            ),
                        ),
                    ),
                )

    def test_runtime_portfolio_distinguishes_unavailable_companies(self):
        from ithute_accounting.persistence.recovery import GrantReviewV1

        item = recovery.CompanyBooksV1(self.scope.company, self.approved)
        other = self.scope.company.model_copy(update={"id": uuid4()})
        extra = recovery.CompanyBooksV1(other, replace(self.approved, company=other.id))
        grants = GrantReviewV1((), (self.scope,))
        with patch.object(recovery, "connect") as connect, patch.object(
            recovery, "authorize", return_value=True
        ) as auth, patch.object(
            recovery, "_inventory", return_value=self.approved
        ) as measure:
            with self.assertRaises(ValueError):
                recovery.verify_runtime_portfolio(None, (extra,), grants)
            connect.assert_not_called()
            db = connect.return_value.__enter__.return_value
            db.execute.return_value.__iter__.return_value = self._privileges()
            db.execute.return_value.fetchall.return_value = self._routines()
            fetched = db.execute.return_value.fetchone
            fetched.return_value = {"escaped": False}
            self.assertEqual(
                recovery.verify_runtime_portfolio(None, (item, extra), grants),
                dict(verified=1, without_reader=1),
            )
            connect.assert_called_once_with(None, read_snapshot=True)
            measure.return_value = replace(self.approved, digest="c" * 64)
            with self.assertRaisesRegex(ValueError, "visibility"):
                recovery.verify_runtime_portfolio(None, (item,), grants)
            auth.return_value = False
            with self.assertRaises(PermissionError):
                recovery.verify_runtime_portfolio(None, (item,), grants)

    def test_unscoped_and_scoped_reader_leaks_fail_before_digest(self):
        from ithute_accounting.persistence.recovery import GrantReviewV1

        item = recovery.CompanyBooksV1(self.scope.company, self.approved)
        grants = GrantReviewV1((), (self.scope,))
        with patch.object(recovery, "connect") as connect, patch.object(
            recovery, "authorize", return_value=True
        ), patch.object(recovery, "_inventory") as measure:
            db = connect.return_value.__enter__.return_value
            db.execute.return_value.__iter__.return_value = self._privileges()
            db.execute.return_value.fetchall.return_value = self._routines()
            for leaks in ([True], [False, True]):
                db.execute.return_value.fetchone.side_effect = [
                    {"escaped": leak} for leak in leaks
                ]
                with self.assertRaisesRegex(PermissionError, "exceeded"):
                    recovery.verify_runtime_portfolio(None, (item,), grants)
            measure.assert_not_called()

    def test_second_reader_must_see_same_journals(self):
        from ithute_accounting.persistence.recovery import GrantReviewV1

        second = self.scope.model_copy(update={"subject": "viewer2"})
        item = recovery.CompanyBooksV1(self.scope.company, self.approved)
        grants = GrantReviewV1((), (self.scope, second))
        with patch.object(recovery, "connect") as connect, patch.object(
            recovery, "authorize", return_value=True
        ) as auth, patch.object(recovery, "_inventory") as measure:
            db = connect.return_value.__enter__.return_value
            db.execute.return_value.__iter__.return_value = self._privileges()
            db.execute.return_value.fetchall.return_value = self._routines()
            db.execute.return_value.fetchone.return_value = {"escaped": False}
            measure.side_effect = [
                self.approved,
                replace(self.approved, digest="b" * 64),
            ]
            with self.assertRaisesRegex(ValueError, "visibility"):
                recovery.verify_runtime_portfolio(None, (item,), grants)
            self.assertEqual(
                [c.args[1] for c in auth.call_args_list], [self.scope, second]
            )
            measure.side_effect = [self.approved, self.approved]
            self.assertEqual(
                recovery.verify_runtime_portfolio(None, (item,), grants),
                dict(verified=1, without_reader=0),
            )

    def test_revoked_reader_cannot_see_rows_even_when_authorization_fails(self):
        from ithute_accounting.persistence.recovery import GrantReviewV1

        former = self.scope.model_copy(update={"subject": "former"})
        item = recovery.CompanyBooksV1(self.scope.company, self.approved)
        grants = GrantReviewV1((former, self.scope), (self.scope,))
        with patch.object(recovery, "connect") as connect, patch.object(
            recovery, "authorize", side_effect=lambda db, scope: scope == self.scope
        ) as auth, patch.object(
            recovery, "_inventory", return_value=self.approved
        ) as measure:
            db = connect.return_value.__enter__.return_value
            db.execute.return_value.__iter__.return_value = self._privileges()
            db.execute.return_value.fetchall.return_value = self._routines()
            db.execute.return_value.fetchone.side_effect = [
                {"escaped": False},
                {"escaped": True},
            ]
            with self.assertRaisesRegex(PermissionError, "exceeded"):
                recovery.verify_runtime_portfolio(None, (item,), grants)
            measure.assert_not_called()
            self.assertEqual(auth.call_args.args[1], former)
            db.execute.return_value.fetchone.side_effect = None
            db.execute.return_value.fetchone.return_value = {"escaped": False}
            self.assertEqual(
                recovery.verify_runtime_portfolio(None, (item,), grants),
                dict(verified=1, without_reader=0),
            )
            measure.assert_called_once_with(db, self.scope.company.id)
            auth.side_effect = None
            auth.return_value = True
            with self.assertRaises(PermissionError):
                recovery.verify_runtime_portfolio(None, (item,), grants)

    @staticmethod
    def _routines():
        return [
            dict(
                signature=signature,
                result=result,
                definer=definer,
                executable=executable is not False,
                restricted=True,
            )
            for signature, (result, definer, executable) in recovery._ROUTINES.items()
        ]

    def test_routine_drift_stops_before_selecting_any_company(self):
        from ithute_accounting.persistence.recovery import GrantReviewV1

        item = recovery.CompanyBooksV1(self.scope.company, self.approved)
        grants = GrantReviewV1((), (self.scope,))
        with patch.object(recovery, "connect") as connect, patch.object(
            recovery, "authorize"
        ) as auth, patch.object(recovery, "_inventory") as measure:
            db = connect.return_value.__enter__.return_value
            db.execute.return_value.__iter__.return_value = self._privileges()
            self.assertEqual(len(self._routines()), 23)
            for signature, change in (
                ("submit(uuid, jsonb)", dict(restricted=False)),
                ("request_cash(uuid, jsonb)", dict(restricted=None)),
                ("open_period(uuid, date)", dict(executable=True)),
                ("move_stock(uuid, jsonb)", dict(executable=False)),
                ("permitted(uuid, text[])", dict(definer=True)),
                ("permitted(uuid, text[])", dict(result="text")),
                ("trade_stock()", dict(executable=True)),
                ("protect_sale()", dict(signature="other()")),
                ("record_change()", None),
            ):
                rows = self._routines()
                row = next(r for r in rows if r["signature"] == signature)
                if change is None:
                    rows.remove(row)
                else:
                    row.update(change)
                db.execute.return_value.fetchall.return_value = rows
                with self.subTest(
                    signature=signature, change=change
                ), self.assertRaises(PermissionError):
                    recovery.verify_runtime_portfolio(None, (item,), grants)
            auth.assert_not_called()
            measure.assert_not_called()
            db.execute.return_value.fetchone.assert_not_called()

    @staticmethod
    def _privileges():
        names = (*recovery._COMPANY_TABLES, "memberships", "audit", "revisions")
        return [
            dict(
                relname=name,
                restricted=True,
                insertable=["company_id"] if name == "customers" else [],
                updatable=["active"] if name == "customers" else [],
            )
            for name in names
        ]

    def test_runtime_privileges_checked_before_any_reader(self):
        from ithute_accounting.persistence.recovery import GrantReviewV1

        item = recovery.CompanyBooksV1(self.scope.company, self.approved)
        grants = GrantReviewV1((), (self.scope,))
        with patch.object(recovery, "connect") as connect, patch.object(
            recovery, "authorize"
        ) as auth, patch.object(recovery, "_inventory") as measure:
            db = connect.return_value.__enter__.return_value
            for name, change in (
                ("memberships", dict(updatable=["active"])),
                ("audit", dict(insertable=["company_id"])),
                ("customers", dict(updatable=["company_id"])),
                ("accounts", dict(restricted=None)),
                ("stock_moves", dict(restricted=False)),
                ("revisions", None),
            ):
                rows = self._privileges()
                selected = next(row for row in rows if row["relname"] == name)
                if change is None:
                    rows.remove(selected)
                else:
                    selected.update(change)
                db.execute.return_value.__iter__.return_value = rows
                with self.subTest(relation=name), self.assertRaises(PermissionError):
                    recovery.verify_runtime_portfolio(None, (item,), grants)
            auth.assert_not_called()
            measure.assert_not_called()
            db.execute.return_value.fetchone.assert_not_called()

    def test_scope_probe_covers_every_company_table_in_the_migrations(self):
        import re
        from pathlib import Path

        migrations = Path(recovery.__file__).parent / "migrations"
        declared = {
            name
            for path in migrations.glob("*.sql")
            for name in re.findall(
                r"CREATE TABLE accounting\.([a-z_]+)", path.read_text(), re.I
            )
        }
        self.assertEqual(len(declared), 25)
        self.assertEqual(
            set(recovery._COMPANY_TABLES) | {"memberships", "audit"}, declared
        )

    def test_scope_probe_requires_approved_audit_role_and_explicit_result(self):
        from unittest.mock import Mock

        db = Mock()
        db.execute.return_value.fetchone.return_value = {"escaped": False}
        for role in ("owner", "admin", "approver", "viewer", "clerk", None):
            recovery._require_scope(db, self.scope.company.id, self.scope.subject, role)
            params = db.execute.call_args.args[1]
            self.assertEqual(params["role"], role)
            self.assertEqual(
                params["may_audit"], role in ("owner", "admin", "approver")
            )
        db.execute.return_value.fetchone.return_value = {"escaped": None}
        with self.assertRaises(PermissionError):
            recovery._require_scope(db)
