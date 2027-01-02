"""Office-specific pinned native plan test; run only where Office is checked out."""
from dataclasses import replace
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path
import unittest

from scripts.independence.test_native_schema_contract import migration


class OfficeNativeSchemaContract(unittest.TestCase):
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


if __name__ == "__main__":
    unittest.main()
