"""Pure contract for explicit profiles; PostgreSQL proof is separate."""
from dataclasses import replace
from importlib.util import module_from_spec,spec_from_file_location
from itertools import combinations
from pathlib import Path
from types import ModuleType
import sys
import unittest
from unittest.mock import patch

ROOT=Path(__file__).resolve().parents[2]/"shared/backend/src/ithute_shared"


def load_contract():
    # Avoid importing the installed app or mocking a database: these two
    # modules are intentionally pure until an explicit transaction is used.
    names=("authority_contract_fixture","authority_contract_fixture.login")
    for name in names:
        package=ModuleType(name)
        package.__path__=[]
        sys.modules[name]=package
    result=[]
    for name,path in ((names[0]+".schema_migrations",ROOT/"schema_migrations.py"),
                      (names[1]+".schema_versions",ROOT/"login/schema_versions.py")):
        spec=spec_from_file_location(name,path)
        module=module_from_spec(spec)
        sys.modules[name]=module
        spec.loader.exec_module(module)
        result.append(module)
    return result


migration,authority=load_contract()


class AuthorityNativeSchemaContract(unittest.TestCase):
    def test_profiles_have_distinct_stable_identities_and_explicit_owner_history(self):
        self.assertEqual(authority.checked_source(),authority.V1_SOURCE)
        seen=set()
        for product in ("identity","security"):
            allowed=authority.EXTRAS if product=="identity" else authority.EXTRAS[:2]
            for size in range(len(allowed)+1):
                for extras in combinations(allowed,size):
                    for secure in (False,True):
                        plan=authority.AuthorityMigration(product,secure,extras)
                        self.assertEqual(plan.identity,
                            authority.AuthorityMigration(product,secure,extras).identity)
                        self.assertNotIn(plan.identity,seen)
                        seen.add(plan.identity)
                        self.assertEqual(plan.schema,"product_login")
                        self.assertEqual(plan.journal_schema,"product_login_schema_history")
                        tables={index.table for index in plan.indexes}
                        self.assertEqual(tables,{"accounts","sessions"}
                            | ({"account_tickets"} if product=="identity" else set())
                            | ({"security_events","security_requests"} if secure else set())
                            | ({"notices"} if "notices" in extras else set()))
        self.assertEqual(len(seen),24)

    def test_exact_ordered_v2_columns_and_changed_v1_pin(self):
        plan=authority.AuthorityMigration("identity",True,authority.EXTRAS)
        self.assertEqual(tuple((i.table,i.columns) for i in plan.indexes),(
            ("sessions",("account","pending_until","expires")),
            ("accounts",("tenant","active","subject")),
            ("account_tickets",("tenant","purpose","expires")),
            ("security_events",("tenant","id")),
            ("security_events",("tenant","reference","id")),
            ("security_requests",("tenant","status","expires")),
            ("notices",("account","visible","created","id")),
        ))
        self.assertEqual(len(authority.V1_FILES),8)
        original=Path.read_bytes
        def altered(path):
            value=original(path)
            return value+b"changed-fixture" if path.name=="organisations.py" else value
        with patch.object(Path,"read_bytes",altered),self.assertRaises(migration.MigrationConflict):
            authority.checked_source()

    def test_profile_cannot_be_implicit_or_ambiguous(self):
        for product,secure,extras in (
            ("imail",False,()),("identity",0,()),("identity",False,[]),
            ("identity",False,("notices","notices")),
            ("identity",False,("withdrawal","notices")),
            ("security",True,("withdrawal",)),("security",True,("unknown",)),
        ):
            with self.subTest(product=product,secure=secure,extras=extras),self.assertRaises(ValueError):
                authority.AuthorityMigration(product,secure,extras)

    def test_wrong_reference_or_version_rejected_before_db_operation(self):
        plan=authority.AuthorityMigration("identity",True,("notices",))
        reference=authority.AuthorityReference(plan.identity,"1"*64,"2"*64,"3"*64,"4"*64)
        for other in (authority.AuthorityMigration("identity",False,("notices",)),
                      authority.AuthorityMigration("security",True,("notices",)),
                      authority.AuthorityMigration("identity",True)):
            with self.assertRaises(migration.MigrationConflict):
                other.transition(None,reference,2)
        with self.assertRaises(migration.MigrationConflict):
            plan.transition(None,migration.Reference(plan.identity,"1"*64,"2"*64,"3"*64),2)
        for version in (0,3,True,"2"):
            with self.assertRaises(ValueError):
                plan.transition(None,reference,version)


if __name__=="__main__":
    unittest.main()
