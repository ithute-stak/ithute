"""Office can run against an injected database without importing the mail host."""

import unittest
from fastapi import HTTPException
from pydantic import ValidationError
from sqlalchemy import MetaData, create_engine
from sqlalchemy.orm import Session

from ithute_office.cloud import (
    Document,
    Library,
    Revision,
    Snapshot,
    VersionStore,
    register_versions,
)


class CloudTests(unittest.TestCase):
    def setUp(self):
        engine = create_engine("sqlite://")
        self.addCleanup(engine.dispose)
        table = register_versions(MetaData())
        table.create(engine)
        self.db = Session(engine)
        self.addCleanup(self.db.close)
        # Reversible test double for the host's secret service.
        self.store = VersionStore(
            table, lambda s: "stored:" + s, lambda s: s.removeprefix("stored:")
        )
        self.owner = "a" * 64
        self.key = dict(
            address="qa@example.invalid",
            kind="docx",
            scope=self.owner,
            document="b" * 32,
        )

    def save(self, previous, text):
        request = Snapshot(
            **self.key,
            previous=previous,
            title="Example",
            pages=[dict(title="", text=text, cells={})],
        )
        return self.store.write(self.db, self.owner, request)

    def test_retry_conflict_and_recovery(self):
        self.save(0, "original")
        self.assertEqual(self.save(0, "original")["revision"], 1)
        with self.assertRaises(HTTPException) as conflict:
            self.save(0, "another edit")
        self.assertEqual(conflict.exception.status_code, 409)
        for previous in range(1, 7):
            self.save(previous, str(previous))
        rows = self.store.history(self.db, self.owner, Document(**self.key))["items"]
        self.assertEqual([v["revision"] for v in rows], [7, 6, 5, 4, 3])
        restored = self.store.read(
            self.db, self.owner, Revision(**self.key, revision=3)
        )
        self.assertEqual(restored["pages"][0]["text"], "2")

    def test_another_owner_cannot_read_or_remove(self):
        self.save(0, "private")
        other = "c" * 64
        for operation in (self.store.read, self.store.remove):
            with self.assertRaises(HTTPException) as denied:
                operation(self.db, other, Revision(**self.key, revision=1))
            self.assertEqual(denied.exception.status_code, 403)
        query = Library(address=self.key["address"], kind="docx")
        self.assertEqual(self.store.listing(self.db, other, query)["items"], [])
        self.assertEqual(
            len(self.store.listing(self.db, self.owner, query)["items"]), 1
        )

    def test_formula_flags_require_a_formula(self):
        with self.assertRaises(ValidationError):
            Snapshot(
                **dict(self.key, kind="xlsx"),
                previous=0,
                title="Sheet",
                pages=[
                    dict(title="Sales", text="", cells={"A1": "42"}, fx={"A1": True})
                ],
            )
