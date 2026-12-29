import unittest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.pool import StaticPool
from ithute_shared.health import management, database, worker_health
from ithute_shared.workers import owner, jobs, metadata


class Health(unittest.TestCase):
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
        self.check = database(self.db, owner, jobs)

    def test_wrong_scope_or_missing_tables(self):
        with self.assertRaises(ValueError):
            management("office", required=[])
        with TestClient(management("other", required=[self.check])) as client:
            self.assertEqual(client.get("/ready").status_code, 503)
            self.assertEqual(client.get("/live").status_code, 204)
        jobs.drop(self.db)
        with TestClient(management("office", required=[self.check])) as client:
            self.assertEqual(client.get("/ready").status_code, 503)

    def test_no_leaks(self):
        def broken(_):
            raise ConnectionError("private information")

        with TestClient(
            management("office", required=[self.check], optional=[broken])
        ) as client:
            self.assertEqual(client.get("/ready").status_code, 204)
            self.assertEqual(
                client.get("/metrics").text,
                "ithute_product_ready 1\nithute_optional_degraded 1\n",
            )
            self.assertEqual(client.get("/openapi.json").status_code, 404)

    def test_backlog(self):
        now = 15
        check = worker_health(self.db, max_delay=5, clock=lambda: now)
        with self.db.begin() as db:
            db.execute(
                jobs.insert().values(
                    tenant="one",
                    identifier="fixture",
                    destination="fixture",
                    topic="fixture",
                    version=1,
                    state="queued",
                    attempt=0,
                    due=10,
                )
            )
        self.assertTrue(check("office"))
        now += 1
        self.assertFalse(check("office"))
        with self.db.begin() as db:
            db.execute(jobs.update().values(state="done"))
        self.assertTrue(check("office"))
