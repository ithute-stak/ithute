"""Pure versioned plan tests; actual database behavior is in native_schema_rehearsal."""
from dataclasses import replace
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path
from types import SimpleNamespace
import sys
import unittest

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

    def test_separate_office_journal_is_bound_to_pinned_plan(self):
        path = Path(__file__).resolve().parents[2] / "products/office/backend/src/ithute_office/cloud/schema_versions.py"
        manifest_spec = spec_from_file_location("office_native_schema_fixture", path)
        manifest = module_from_spec(manifest_spec)
        manifest_spec.loader.exec_module(manifest)
        plan = migration.MigrationPlan(manifest.SCHEMA, manifest.checked_baseline(),
            tuple(migration.IndexSpec(*item) for item in manifest.V2_INDEXES),
            journal_schema=manifest.HISTORY_SCHEMA)
        self.assertEqual(plan.journal, '"office_version_history"."native_schema_history_v1"')
        self.assertNotEqual(plan.identity, replace(plan, journal_schema=None).identity)
        self.assertNotEqual(plan.identity, replace(plan, journal_schema="other_history").identity)
        for name in ("public", "pg_catalog", "information_schema"):
            with self.subTest(name=name), self.assertRaises(ValueError):
                replace(plan, journal_schema=name)
        self.assertEqual(tuple(index.columns for index in plan.indexes),
                         (("owner", "kind", "document", "revision"), ("owner", "kind", "created")))

    def test_transaction_guard_rejects_dbapi_autocommit_and_unprivate_owner(self):
        for auto, private in ((True, True), (None, True), (False, False)):
            db = SimpleNamespace(dialect=SimpleNamespace(name="postgresql"),
                in_transaction=lambda: True,
                connection=SimpleNamespace(driver_connection=SimpleNamespace(autocommit=auto)),
                engine=SimpleNamespace(hide_parameters=private))
            with self.subTest(auto=auto, private=private), self.assertRaises(ValueError):
                migration.MigrationPlan._transaction(db)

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
