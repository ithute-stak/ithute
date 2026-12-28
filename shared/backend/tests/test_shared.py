import json
import logging
import unittest
from pathlib import Path

from fastapi import Depends, FastAPI, Request
from fastapi.testclient import TestClient
from ithute_shared import (
    Database,
    DatabaseSettings,
    Principal,
    install_api,
    require_tenant,
)
from sqlalchemy import text


class Storage(unittest.TestCase):
    def test_config(self):
        for url in ("", "bad-secret", "postgresql://host:bad/db"):
            with self.assertRaisesRegex(
                ValueError, "^Missing or invalid DATABASE_URL$"
            ):
                DatabaseSettings.load({"DATABASE_URL": url})
        settings = DatabaseSettings.load(
            {"DATABASE_URL": "postgresql://name:secret@host/db"}
        )
        self.assertNotIn("secret", repr(settings))

    def test_commit_rollback_and_request_cleanup(self):
        db = Database(DatabaseSettings("sqlite://"))
        self.addCleanup(db.close)
        with db.transaction() as session:
            session.execute(text("create table sample (n integer)"))
            session.execute(text("insert into sample values (1)"))
        with self.assertRaises(RuntimeError), db.transaction() as session:
            session.execute(text("insert into sample values (2)"))
            raise RuntimeError
        dependency = db.get_db()
        next(dependency).execute(text("insert into sample values (3)"))
        dependency.close()
        with db.transaction() as session:
            self.assertEqual(session.scalars(text("select n from sample")).all(), [1])


class Access(unittest.TestCase):
    def setUp(self):
        app = FastAPI()
        self.logger = logging.getLogger("shared.test")
        install_api(app, self.logger)

        async def verify(request: Request):
            if request.headers.get("authorization") == "Bearer test-only":
                return Principal("subject", "one")
            return None

        dependency = Depends(require_tenant(verify))

        @app.get("/{tenant_id}")
        def route(identity: Principal = dependency):
            return {"subject": identity.subject}

        self.client = TestClient(app)
        self.addCleanup(self.client.close)

    def test_invalid_identity(self):
        for args in (("", "one"), ("user", " ")):
            with self.assertRaises(ValueError):
                Principal(*args)

    def test_contract(self):
        cases = json.loads(
            (
                Path(__file__).resolve().parents[2] / "contracts/v1/errors.json"
            ).read_text()
        )
        for item, headers in zip(
            cases,
            [{"X-Tenant": "two"}, {"Authorization": "Bearer test-only"}],
            strict=True,
        ):
            response = self.client.get("/two", headers=headers)
            self.assertEqual(response.status_code, item["status"])
            request_id = response.headers["X-Request-ID"]
            self.assertRegex(request_id, "^[0-9a-f]{32}$")
            self.assertEqual(response.json(), dict(item["body"], request_id=request_id))

    def test_correlation_and_minimal_logging(self):
        with self.assertLogs(self.logger, level="INFO") as logs:
            response = self.client.get(
                "/one?private=value",
                headers={
                    "Authorization": "Bearer test-only",
                    "X-Request-ID": "untrusted",
                },
            )
        self.assertEqual(response.json(), {"subject": "subject"})
        (record,) = logs.records
        self.assertEqual(record.request_id, response.headers["X-Request-ID"])
        self.assertNotEqual(record.request_id, "untrusted")
        self.assertEqual(record.status_code, 200)
        self.assertNotIn("test-only", str(vars(record)))
        self.assertNotIn("private=value", str(vars(record)))
