from unittest import TestCase

from sqlalchemy import Column, Integer, MetaData, Table, create_engine

from ithute_shared.business_store import BusinessStore


class BusinessStoreTests(TestCase):
    def setUp(self):
        self.base = MetaData(schema="billing")
        Table("items", self.base, Column("id", Integer, primary_key=True))
        self.new = Table(
            "changes",
            MetaData(schema="billing"),
            Column("id", Integer, primary_key=True),
        )

    def test_reject_cross_product_metadata(self):
        with self.assertRaises(ValueError):
            BusinessStore("hosting", "tenant", self.base)
        other = Table("other", MetaData(schema="domains"), Column("id", Integer))
        with self.assertRaises(ValueError):
            BusinessStore("billing", "tenant", self.base, [("r2", other)])

    def test_require_distinct_ordered_steps(self):
        with self.assertRaises(ValueError):
            BusinessStore("billing", "tenant", self.base, [("baseline", self.new)])
        with self.assertRaises(ValueError):
            BusinessStore(
                "billing", "tenant", self.base, [("r1", self.new), ("r2", self.new)]
            )

    def test_reject_other_database_engines(self):
        engine = create_engine("sqlite://")
        self.addCleanup(engine.dispose)
        store = BusinessStore("billing", "tenant", self.base)
        with engine.begin() as db:
            with self.assertRaises(ValueError):
                store.plan(db)
            with self.assertRaises(ValueError):
                store.apply(db)
