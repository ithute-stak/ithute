import os
import shutil
import tempfile
import unittest
from pathlib import Path

from check import check_package, python_errors


class Boundaries(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.addCleanup(os.chdir, Path.cwd())
        shutil.copytree(
            "products/imail",
            Path(tmp.name, "products/imail"),
            ignore=shutil.ignore_patterns(".dart_tool", "build", "*.egg-info", ".venv"),
        )
        os.chdir(tmp.name)
        self.root = Path("products/imail")
        self.source = self.root / "backend/src/ithute_imail/main.py"

    def errors(self, path, code, own="imail"):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(code)
        return list(python_errors(path, own, {"ithute_imail", "ithute_office"}))

    def test_forbidden_dependencies(self):
        for code in (
            "from ithute_office import create_app",
            "import app.models",
            "from .. import sibling",
            "importlib.import_module('ithute_office.db')",
            "import products.accounting",
            "import sqlalchemy",
        ):
            with self.subTest(code=code):
                self.assertTrue(self.errors(self.source, code))

    def test_mail_sanitizer_is_confined_to_the_policy_module(self):
        policy = self.source.parent / "sanitizer.py"
        self.assertFalse(self.errors(policy, "import nh3"))
        self.assertTrue(self.errors(self.source, "import nh3"))
        self.assertTrue(self.errors(policy, "import bleach"))

    def test_notification_dependencies(self):
        push = self.source.parent / "notifications/push.py"
        for module in ("httpx", "jwt", "cryptography"):
            self.assertFalse(self.errors(push, f"import {module}"))
            self.assertTrue(self.errors(self.source, f"import {module}"))
        self.assertTrue(self.errors(push, "from app.core.security import hash_token"))
        self.assertTrue(
            self.errors(
                Path("apps/backend/app/services/mail_notifications.py"),
                "from ithute_imail.notifications.push import PushService",
                None,
            )
        )

    def test_settings_use_only_the_product_bridge(self):
        settings = self.source.parent / "settings/storage.py"
        self.assertTrue(
            self.errors(settings, "from app.services.webmail import _redis")
        )
        self.assertTrue(
            self.errors(
                Path("apps/backend/app/services/mail_settings.py"),
                "from ithute_imail.settings.storage import DisplayNames",
                None,
            )
        )
        self.assertFalse(
            self.errors(
                Path("apps/backend/app/services/mail_settings.py"),
                "from ithute_imail.settings import personalisation, preferences, routes, storage",
                None,
            )
        )

    def test_office_boundaries(self):
        cloud = Path("products/office/backend/src/ithute_office/cloud/store.py")
        self.assertFalse(self.errors(cloud, "from sqlalchemy import Table", "office"))
        for code in ("from app.db import session", "import ithute_imail"):
            self.assertTrue(self.errors(cloud, code, "office"))
        self.assertTrue(
            self.errors(
                Path("apps/backend/app/services/mail_office.py"),
                "from ithute_office.cloud.store import VersionStore",
                None,
            )
        )

    def test_document_engine_isolation(self):
        engine = Path("products/business_documents/engine/src/ithute_document_engine/archive.py")
        for code in ("import app", "import ithute_imail", "import ithute_accounting", "from .. import data"):
            self.assertTrue(self.errors(engine, code, "business_documents"))
        self.assertFalse(self.errors(engine, "from .documents import Document", "business_documents"))
        bridge = self.source.parent / "business/archive.py"
        self.assertTrue(self.errors(bridge, "import sqlalchemy"))
        self.assertFalse(self.errors(bridge, "from ithute_document_engine.archive import *"))
        self.assertTrue(self.errors(self.source, "import ithute_document_engine"))
        self.assertTrue(self.errors(self.source, "import ithute_business_documents"))

    def test_business_dependencies(self):
        workspace = self.source.parent / "business/service.py"
        self.assertFalse(self.errors(workspace, "import sqlalchemy"))
        test = self.root / "backend/tests/test_business.py"
        self.assertFalse(self.errors(test, "from sqlalchemy import MetaData"))
        self.assertTrue(self.errors(test, "from sqlalchemy import create_engine"))
        for code in ("import app.models", "from ithute_accounting import ledger"):
            self.assertTrue(self.errors(workspace, code))
        self.assertTrue(
            self.errors(self.source.parent / "auth/login.py", "import sqlalchemy")
        )
        self.assertTrue(
            self.errors(
                Path("apps/backend/app/services/mail_business.py"),
                "from ithute_imail.business.workspace import Workspace",
                None,
            )
        )

    def test_local_imports(self):
        self.assertFalse(
            self.errors(self.source, "from . import service\nimport fastapi")
        )

    def test_shared_imports(self):
        self.source.write_text("from ithute_shared import Database")
        self.assertTrue(list(python_errors(self.source, "imail", set())))
        self.assertFalse(
            list(python_errors(self.source, "imail", set(), uses_shared=True))
        )
        self.source.write_text("from ithute_shared.database import Database")
        self.assertTrue(
            list(python_errors(self.source, "imail", set(), uses_shared=True))
        )
        self.assertTrue(
            self.errors(Path("shared/backend/helper.py"), "import app.models", None)
        )

    def test_native_schema_migration_api_is_explicit_and_not_runtime(self):
        code = "from ithute_shared.schema_migrations import IndexSpec, MigrationConflict, MigrationPlan"
        for own in ("developer", "customer_operations", "hardware", "operations",
                    "hosting", "domains", "mail_operations", "billing", "business_documents"):
            source = Path("products", own, "backend", "src", "ithute_"+own)
            source.mkdir(parents=True, exist_ok=True)
            migration = source / "migrations.py"
            runtime = source / "main.py"
            for path in (migration, runtime):
                path.write_text(code)
            self.assertFalse(list(python_errors(migration, own, set(), uses_shared=True)))
            self.assertTrue(list(python_errors(migration, own, set(), uses_shared=False)))
            self.assertTrue(list(python_errors(runtime, own, set(), uses_shared=True)))
            migration.write_text("from ithute_shared.schema_migrations import _shape")
            self.assertTrue(list(python_errors(migration, own, set(), uses_shared=True)))
        source = self.source.with_name("migrations.py")
        source.write_text(code)
        self.assertTrue(list(python_errors(source, "imail", set(), uses_shared=True)))
        office = Path("products/office/backend/src/ithute_office/cloud/schema_versions.py")
        self.assertTrue(self.errors(office, code, "office"))
        self.assertFalse(self.errors(office, "from hashlib import sha256", "office"))

    def test_reviewed_check_alias_is_billing_migration_only(self):
        code = "from ithute_shared.schema_migrations import VarcharAnyCheck"
        for own in ("billing", "developer", "customer_operations", "hardware",
                    "operations", "hosting", "domains", "mail_operations",
                    "business_documents", "identity", "security", "accounting", "office", "imail"):
            package = Path("products", own, "backend", "src", "ithute_"+own)
            package.mkdir(parents=True, exist_ok=True)
            for name in ("migrations.py", "main.py", "service.py"):
                path = package / name
                path.write_text(code)
                with self.subTest(product=own, file=name):
                    self.assertEqual(bool(list(python_errors(path, own, set(), uses_shared=True))),
                                     not (own == "billing" and name == "migrations.py"))
                    self.assertTrue(list(python_errors(path, own, set(), uses_shared=False)))
        billing = Path("products/billing/backend/src/ithute_billing/migrations.py")
        for symbol in ("_shape", "_catalog", "_canonical_checks"):
            billing.write_text("from ithute_shared.schema_migrations import "+symbol)
            self.assertTrue(list(python_errors(billing, "billing", set(), uses_shared=True)))

    def test_lifecycle_public_api_and_fixture_boundaries(self):
        runtime = Path("products/identity/backend/src/ithute_identity/main.py")
        fixture = Path("products/identity/backend/tests/test_independent_lifecycle.py")
        def identity_errors(path, code, *, uses_shared=True):
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(code)
            return list(python_errors(path, "identity", set(), uses_shared=uses_shared))
        for code in ("from ithute_shared.login.storage import accounts",
                     "from sqlalchemy import create_engine", "import pyotp"):
            self.assertFalse(identity_errors(fixture, code))
            self.assertTrue(identity_errors(fixture, code, uses_shared=False))
            self.assertTrue(identity_errors(runtime, code))
            self.assertTrue(identity_errors(fixture.with_name("other.py"), code))
        self.assertTrue(identity_errors(fixture, "from ithute_shared.login.storage import arbitrary"))
        self.assertTrue(identity_errors(fixture, "import ithute_accounting"))
        self.assertFalse(identity_errors(runtime, "from ithute_shared import Lifecycle"))
        self.assertTrue(identity_errors(runtime, "from ithute_shared.login.lifecycle import Lifecycle"))
        workload = Path("products/accounting/backend/tests/test_restored_statement_workload.py")
        code = "from measure_restored_statements import workload_order"
        self.assertFalse(self.errors(workload, code, "accounting"))
        self.assertTrue(self.errors(workload.with_name("other.py"), code, "accounting"))
        self.assertTrue(self.errors(workload, "from measure_restored_statements import arbitrary", "accounting"))

    def test_search_bridge(self):
        bridge = Path("apps/backend/app/services/mail_search.py")
        code = (
            "from ithute_imail.search import MailSearchPlan, filter_attachment_rows, "
            "literal_search_args, message_timestamp, parse_mail_search, search_args"
        )
        self.assertFalse(self.errors(bridge, code, None))
        self.assertTrue(
            self.errors(bridge, code + "\ndef search_args(q): return q", None)
        )
        self.assertTrue(
            self.errors(
                bridge, "from ithute_imail.search.criteria import search_args", None
            )
        )
        self.assertTrue(self.errors(bridge.with_name("other.py"), code, None))

    def test_contacts_bridge(self):
        bridge = Path("apps/backend/app/services/mail_contacts.py")
        self.assertTrue(
            self.errors(
                bridge, "from ithute_imail.contacts.store import ContactStore", None
            )
        )
        self.assertTrue(
            self.errors(
                bridge.with_name("other.py"),
                "from ithute_imail.contacts import ContactStore",
                None,
            )
        )
        self.assertFalse(self.errors(self.source, "import redis\nimport pydantic"))
        self.assertTrue(self.errors(self.source, "import redis", "office"))

    def test_composition(self):
        api = "from ithute_imail import create_app"
        main = Path("apps/backend/app/main.py")
        self.assertFalse(self.errors(main, api, None))
        self.assertTrue(
            self.errors(main, "from ithute_imail.main import create_app", None)
        )
        for path in ("apps/backend/app/api.py", "shared/backend/utils.py"):
            self.assertTrue(self.errors(Path(path), api, None))

    def test_manifests(self):
        self.assertFalse(list(check_package(self.root)))
        with (self.root / "backend/pyproject.toml").open("a") as f:
            f.write('\ntest = ["ithute-office"]\n')
        with (self.root / "frontend/pubspec.yaml").open("a") as f:
            f.write(
                "dependency_overrides:\n  ithute_office:\n    path: ../../office/frontend\n"
            )
        self.assertEqual(len(list(check_package(self.root))), 2)

    def test_incomplete_pair(self):
        self.source.unlink()
        self.assertIn(f"missing {self.source}", check_package(self.root))
