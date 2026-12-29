import unittest
from dataclasses import replace
from uuid import uuid4

from sqlalchemy import create_engine, select
from sqlalchemy.pool import StaticPool

from ithute_shared.integrations import Integrations, Event, Result, Receipt
from ithute_shared.workers import Worker, metadata, owner, jobs


class Delivery(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.db = create_engine(
            "sqlite://",
            poolclass=StaticPool,
            connect_args={"check_same_thread": False},
            execution_options={"schema_translate_map": {"product_workers": None}},
        )
        self.addCleanup(self.db.dispose)
        metadata.create_all(self.db)
        with self.db.begin() as db:
            db.execute(owner.insert().values(product="office"))
        self.now = 1
        self.routes = Integrations("office", timeout=1)
        self.job = Event("office", "one", "imail", "document.saved", uuid4())
        self.worker = self.start(self.routes)

    def start(self, routes):
        return Worker(
            self.db, routes, attempts=2, lease_seconds=5, clock=lambda: self.now
        )

    def status(self):
        with self.db.connect() as db:
            return db.execute(select(jobs.c.state)).scalar_one()

    def test_restart_and_stale_result(self):
        self.assertTrue(self.worker.enqueue(self.job))
        self.assertFalse(self.worker.enqueue(self.job))
        with self.assertRaises(ValueError):
            self.worker.enqueue(replace(self.job, topic="different"))
        first = self.worker.claim()
        other = self.start(self.routes)
        self.assertIsNone(other.claim())
        self.now += 5
        self.assertFalse(self.worker.finish(first, Result.ACCEPTED))
        second = other.claim()
        self.assertEqual(second.attempt, 2)
        self.assertFalse(self.worker.finish(first, Result.ACCEPTED))
        self.assertTrue(other.finish(second, Result.ACCEPTED))
        self.assertFalse(self.worker.enqueue(self.job))
        self.assertEqual(self.status(), "done")

    def test_cancel_and_limits(self):
        with self.assertRaises(ValueError):
            self.start(Integrations("other", timeout=1))
        with self.assertRaises(ValueError):
            self.worker.enqueue(replace(self.job, product="other"))
        self.worker.enqueue(self.job)
        claim = self.worker.claim()
        self.assertFalse(self.worker.cancel(replace(self.job, tenant="other")))
        self.assertTrue(self.worker.cancel(self.job))
        self.assertFalse(self.worker.finish(claim, Result.ACCEPTED))
        self.now += 50
        self.assertIsNone(self.worker.claim())
        self.assertEqual(self.status(), "cancelled")

    def test_abandoned_attempts(self):
        self.worker.enqueue(self.job)
        for attempt in (1, 2):
            self.assertEqual(self.worker.claim().attempt, attempt)
            self.now += 5
        self.assertIsNone(self.worker.claim())
        self.assertEqual(self.status(), "failed")

    async def test_retry_budget(self):
        async def receive(event):
            raise ConnectionError("offline")

        self.routes.register("one", "imail", "document.saved", receive)
        self.worker.enqueue(self.job)
        self.assertTrue(await self.worker.run_once())
        self.assertEqual(self.status(), "queued")
        self.assertFalse(await self.worker.run_once())
        self.now += 2
        self.assertTrue(await self.worker.run_once())
        self.assertEqual(self.status(), "failed")

    async def test_disabled(self):
        self.worker.enqueue(self.job)
        self.assertTrue(await self.worker.run_once())
        self.assertEqual(self.status(), "disabled")

    async def test_recovery(self):
        seen = set()

        async def receive(event):
            if event not in seen:
                seen.add(event)
                raise TimeoutError
            return Receipt(event, Result.ACCEPTED)

        self.routes.register("one", "imail", "document.saved", receive)
        self.worker.enqueue(self.job)
        await self.worker.run_once()
        self.now += 2
        await self.worker.run_once()
        self.assertEqual(seen, {self.job})
        self.assertEqual(self.status(), "done")
