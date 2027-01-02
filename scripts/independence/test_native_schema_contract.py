"""Pure versioned plan tests; actual database behavior is in native_schema_rehearsal."""
from dataclasses import replace
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path
from types import SimpleNamespace
import sys
import unittest
from unittest.mock import Mock, patch

# The pure plan objects require no database driver or installed app. Hosted
# native_schema_rehearsal separately imports the actual installed packages.
path = Path(__file__).resolve().parents[2] / "shared/backend/src/ithute_shared/schema_migrations.py"
spec = spec_from_file_location("native_schema_contract_fixture", path)
migration = module_from_spec(spec)
sys.modules[spec.name] = migration
spec.loader.exec_module(migration)


class NativeSchemaContract(unittest.TestCase):
    def test_digest_binds_versioned_source_schema_and_ordered_index_columns(self):
        index = migration.IndexSpec("ix_native_v2_fixture", "audit", ("tenant_id", "resource_id"))
        plan = migration.MigrationPlan("developer", "a"*64, (index,))
        self.assertEqual(plan.identity, migration.MigrationPlan("developer", "a"*64, (index,)).identity)
        for changed in (
            replace(plan, schema="operations"),
            replace(plan, baseline_source="b"*64),
            replace(plan, indexes=(replace(index, columns=tuple(reversed(index.columns))),)),
            replace(plan, indexes=(replace(index, table="access_requests"),)),
        ):
            self.assertNotEqual(changed.identity, plan.identity)

    def test_reject_invalid_identifiers_and_duplicate_or_mutable_spec(self):
        for name in ("public.audit", 'x"; DROP TABLE', "", "X", "a"*64):
            with self.subTest(name=name), self.assertRaises(ValueError):
                migration.IndexSpec(name, "audit", ("tenant_id",))
        for columns in ((), ("tenant_id","tenant_id"), ["tenant_id"]):
            with self.subTest(columns=columns), self.assertRaises(ValueError):
                migration.IndexSpec("ix_native_v2_fixture", "audit", columns)
        index = migration.IndexSpec("ix_native_v2_fixture", "audit", ("tenant_id",))
        with self.assertRaises(ValueError):
            migration.MigrationPlan("developer", "a"*64, (index,index))
        with self.assertRaises(ValueError):
            migration.MigrationPlan("developer", "a"*64, [index])

    def test_transaction_guard_rejects_dbapi_autocommit_and_unprivate_owner(self):
        for auto, private in ((True, True), (None, True), (False, False)):
            db = SimpleNamespace(dialect=SimpleNamespace(name="postgresql"),
                in_transaction=lambda: True,
                connection=SimpleNamespace(driver_connection=SimpleNamespace(autocommit=auto)),
                engine=SimpleNamespace(hide_parameters=private))
            with self.subTest(auto=auto, private=private), self.assertRaises(ValueError):
                migration.MigrationPlan._transaction(db)

    def test_only_exact_reviewed_varchar_any_alias_changes_fingerprint_spelling(self):
        for table, name, column, values, original_sql, restored_sql in (
            ("catalog_proposal_decisions_v1", "catalog_proposal_outcome", "outcome", ("approved", "rejected"),
             "CHECK (((outcome)::text = ANY ((ARRAY['approved'::character varying, 'rejected'::character varying])::text[])))",
             "CHECK (((outcome)::text = ANY (ARRAY[('approved'::character varying)::text, ('rejected'::character varying)::text])))"),
            ("local_trial_history_v1", "local_trial_operation", "operation", ("start", "cancel"),
             "CHECK (((operation)::text = ANY ((ARRAY['start'::character varying, 'cancel'::character varying])::text[])))",
             "CHECK (((operation)::text = ANY (ARRAY[('start'::character varying)::text, ('cancel'::character varying)::text])))"),
        ):
            alias = migration.VarcharAnyCheck(table, name, column, values)
            original = [table, name, "c", True, original_sql]
            restored = [table, name, "c", True, restored_sql]
            self.assertEqual(alias.rows(), (original, restored))
            catalog = {"constraints": [restored], "columns": [[table, column, "character varying"]]}
            expected = {**catalog, "constraints": [original]}
            self.assertEqual(migration._canonical_checks(catalog, (alias,)), expected)
            self.assertEqual(catalog["constraints"], [restored])
            self.assertEqual(migration._canonical_checks(expected, (alias,)), expected)
            self.assertEqual(migration._canonical_checks(catalog, ()), catalog)
            for different in (
                ["another_table", *restored[1:]], [table, "different_check", *restored[2:]],
                [table, name, "f", *restored[3:]], [table, name, "c", False, restored_sql],
                [*restored[:-1], restored_sql.replace(values[0], "other")],
                [*restored[:-1], restored_sql.replace(column, "other_column")],
                [*restored[:-1], restored_sql.replace(" = ANY", " <> ANY")],
                [*restored[:-1], restored_sql.replace("character varying", "character")],
            ):
                self.assertEqual(alias.canonical(different), different)
                self.assertNotEqual(migration.digest({"constraints": [alias.canonical(different)]}),
                                    migration.digest({"constraints": [original]}))
            extra = {**catalog, "constraints": [restored, ["extra", "constraint", "c", True, "CHECK (true)"]]}
            self.assertEqual(len(migration._canonical_checks(extra, (alias,))["constraints"]), 2)
            index = migration.IndexSpec("ix_native_v2_fixture", "audit", ("tenant_id",))
            plan = migration.MigrationPlan("billing", "a"*64, (index,))
            # A display-only equivalence does not invalidate an original
            # correctly recorded history or change other plans' identity.
            self.assertEqual(replace(plan, varchar_checks=(alias,)).identity, plan.identity)
            with self.assertRaises(ValueError):
                replace(plan, varchar_checks=(alias, alias))
        for values in ((), ("start","start"), ("x' OR true",), ["start"]):
            with self.assertRaises(ValueError):
                migration.VarcharAnyCheck("fixture", "checked", "operation", values)

    def test_verify_current_does_not_adopt_unjournaled_or_modify_native_history(self):
        plan = migration.MigrationPlan("hardware", "a"*64,
            (migration.IndexSpec("ix_native_v2_fixture", "audit", ("tenant_id",)),))
        ref = migration.Reference(plan.identity, "0"*64, "1"*64, "2"*64)
        with self.assertRaises(migration.MigrationConflict):
            plan.verify_current(None, replace(ref, plan="wrong"))
        db = Mock()
        with patch.object(migration.MigrationPlan, "_lock") as lock, \
             patch.object(migration.MigrationPlan, "_journal_exists", return_value=False), \
             patch.object(migration.MigrationPlan, "_fingerprints", return_value=(ref.v1, ref.journal)), \
             patch.object(migration.MigrationPlan, "_create_journal") as create, \
             patch.object(migration.MigrationPlan, "_append") as append:
            self.assertEqual(plan.verify_current(db, ref), 1)
            lock.assert_called_once_with(db)
            create.assert_not_called()
            append.assert_not_called()
        with patch.object(migration.MigrationPlan, "_lock"), \
             patch.object(migration.MigrationPlan, "_journal_exists", return_value=False), \
             patch.object(migration.MigrationPlan, "_fingerprints", return_value=(ref.v2, ref.journal)):
            with self.assertRaises(migration.MigrationConflict):
                plan.verify_current(db, ref)
        with patch.object(migration.MigrationPlan, "_lock"), \
             patch.object(migration.MigrationPlan, "_journal_exists", return_value=True), \
             patch.object(migration.MigrationPlan, "_verify_journal") as verify, \
             patch.object(migration.MigrationPlan, "_history", return_value=(2,2,"receipt")) as history:
            self.assertEqual(plan.verify_current(db, ref), 2)
            verify.assert_called_once_with(db, ref)
            history.assert_called_once_with(db, ref)
        with patch.object(migration.MigrationPlan, "_lock"), \
             patch.object(migration.MigrationPlan, "_journal_exists", return_value=True), \
             patch.object(migration.MigrationPlan, "_verify_journal", side_effect=migration.MigrationConflict("grant drift")):
            with self.assertRaises(migration.MigrationConflict):
                plan.verify_current(db, ref)

    def test_extension_fingerprint_requires_private_transaction_and_product_prefix(self):
        plan = migration.MigrationPlan("hardware", "a"*64,
            (migration.IndexSpec("ix_native_v2_fixture", "audit", ("tenant_id",)),),
            journal_schema="hardware_journal")
        for schema in ("public", "hardware", "hardware_journal", "office_receipts", "hardware.foo"):
            with self.subTest(schema=schema), self.assertRaises(ValueError):
                plan.extension_fingerprint(None, schema)
        db = SimpleNamespace(dialect=SimpleNamespace(name="postgresql"),
            in_transaction=lambda: True,
            connection=SimpleNamespace(driver_connection=SimpleNamespace(autocommit=True)),
            engine=SimpleNamespace(hide_parameters=True))
        with self.assertRaises(ValueError):
            plan.extension_fingerprint(db, "hardware_receipts_v1")
        db.connection.driver_connection.autocommit = False
        with patch.object(migration, "_catalog", return_value={"tables":[["maintenance"]]}) as catalog:
            self.assertEqual(plan.extension_fingerprint(db, "hardware_receipts_v1"),
                             migration.digest({"tables":[["maintenance"]]}))
            catalog.assert_called_once_with(db,"hardware_receipts_v1")

    def test_wrong_reference_stops_before_database_operation(self):
        index = migration.IndexSpec("ix_native_v2_fixture", "audit", ("tenant_id",))
        plan = migration.MigrationPlan("developer", "a"*64, (index,))
        reference = migration.Reference("wrong", "0"*64, "1"*64, "2"*64)
        with self.assertRaises(migration.MigrationConflict):
            plan.transition(None, reference, 2)
        for version in (3, True):
            with self.assertRaises(ValueError):
                plan.transition(None, replace(reference, plan=plan.identity), version)


if __name__ == "__main__":
    unittest.main()
