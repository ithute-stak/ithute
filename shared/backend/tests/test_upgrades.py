from unittest import TestCase
from sqlalchemy import create_engine
from ithute_shared.login.storage import metadata, deployment
from ithute_shared.login.upgrades import plan, apply
from ithute_shared.login.organisations import organisations


class UpgradeTests(TestCase):
    def setUp(self):
        self.engine = create_engine(
            "sqlite://",
            execution_options={"schema_translate_map": {"product_login": None}},
        )
        self.addCleanup(self.engine.dispose)
        metadata.create_all(self.engine)
        with self.engine.begin() as conn:
            conn.execute(deployment.insert().values(product="office"))

    def test_read_only_plan(self):
        with self.engine.begin() as conn:
            requested = ["organisations", "account_tickets"]
            with self.assertRaises(ValueError):
                plan(conn, "imail", requested)
            with self.assertRaises(ValueError):
                plan(conn, "office", ["unknown"])
            with self.assertRaises(ValueError):
                apply(conn, "office", requested)
            self.assertEqual(
                plan(conn, "office", requested), ("account_tickets", "organisations")
            )
            organisations.create(conn)
            self.assertEqual(plan(conn, "office", requested), ("account_tickets",))

    def test_reject_unrecognised_table(self):
        with self.engine.begin() as conn:
            conn.exec_driver_sql("CREATE TABLE organisations (tenant VARCHAR)")
            with self.assertRaisesRegex(ValueError, "drift"):
                plan(conn, "office", ["organisations"])
