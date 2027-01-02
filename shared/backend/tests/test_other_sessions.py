from unittest import TestCase

from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.pool import StaticPool

from ithute_shared import ProductAccess
from ithute_shared.login import ProductLogin
from ithute_shared.login.storage import deployment, metadata
from ithute_shared.security import ProductSecurity
from ithute_shared.security.storage import events, metadata as guard


class OtherSessionsTests(TestCase):
    def login(self, secured=True, enabled=True):
        engine = create_engine(
            "sqlite://",
            poolclass=StaticPool,
            connect_args={"check_same_thread": False},
            execution_options={"schema_translate_map": {"product_login": None}},
        )
        self.addCleanup(engine.dispose)
        metadata.create_all(engine)
        with engine.begin() as db:
            db.execute(deployment.insert().values(product="identity"))
        if secured:
            guard.create_all(engine)
        policy = ProductSecurity("identity", engine) if secured else None
        login = ProductLogin("identity", engine, security=policy)
        app = FastAPI()
        ProductAccess("identity", login, review_other_sessions=enabled).install(app)
        self.client = self.enterContext(TestClient(app))
        self.path = "/api/v1/identity/tenants/red/security/"
        self.password = "synthetic fixture only"
        for tenant in ("red", "blue"):
            login.provision(tenant, "member", "username", [], password=self.password)
        self.store = login
        self.client.headers["authorization"] = "Bearer " + self.issue("red")

    def issue(self, tenant):
        return self.store.local(tenant, "username", self.password)["token"]

    def test_only_enabled_with_security_and_product_opt_in(self):
        for secured, enabled in ((True, False), (False, True)):
            self.login(secured, enabled)
            self.assertEqual(
                self.client.post(self.path + "sign-out-others", json={}).status_code,
                404,
            )

            self.assertEqual(
                self.client.get(self.path + "session-status").status_code, 404
            )

    def test_status_after_lost_reply_is_read_only_and_account_scoped(self):
        self.login()
        self.issue("blue")
        for _ in range(2):
            self.issue("red")
        path = self.path + "session-status"
        denied = self.client.get(path.replace("/red/", "/blue/"))
        self.assertEqual(denied.status_code, 403)
        listing = self.client.get(self.path + "sessions").json()
        current = next(row["id"] for row in listing if row["current"])
        reviewed = sorted(row["id"] for row in listing if not row["current"])
        self.assertEqual(len(reviewed), 2)
        self.assertEqual(
            self.client.get(path).json(),
            {
                "product": "identity",
                "tenant": "red",
                "current": current,
                "others": reviewed,
            },
        )
        self.assertEqual(
            self.client.post(
                self.path + "sign-out-others",
                json={"sessions": reviewed, "selected": reviewed[:1]},
            ).status_code,
            200,
        )
        for _ in range(2):
            response = self.client.get(path)
            self.assertIn("no-store", response.headers["cache-control"])
            self.assertEqual(
                response.json(),
                {
                    "product": "identity",
                    "tenant": "red",
                    "current": current,
                    "others": reviewed[1:],
                },
            )
        with self.store.engine.connect() as db:
            self.assertEqual(
                list(
                    db.scalars(
                        select(events.c.reference).where(
                            events.c.action == "session.revoked"
                        )
                    )
                ),
                reviewed[:1],
            )

    def test_status_refuses_untracked_device_and_oversized_inventory(self):
        from ithute_shared.login.storage import sessions
        from ithute_shared.security.storage import devices
        from time import time

        self.login()
        self.issue("red")
        path = self.path + "session-status"
        key = self.client.get(path).json()["others"][0]
        with self.store.engine.begin() as db:
            account = db.scalar(select(devices.c.account).where(devices.c.id == key))
            db.execute(devices.delete().where(devices.c.id == key))
        self.assertEqual(self.client.get(path).status_code, 409)
        self.assertEqual(
            self.client.post(
                self.path + "sign-out-others", json={"sessions": [key]}
            ).status_code,
            409,
        )
        with self.store.engine.begin() as db:
            now = int(time())
            db.execute(
                sessions.delete().where(
                    sessions.c.account == account,
                    ~sessions.c.fingerprint.in_(select(devices.c.fingerprint)),
                )
            )
            db.execute(
                sessions.insert(),
                [
                    dict(account=account, fingerprint=str(i), expires=now + 120)
                    for i in range(257)
                ],
            )
            db.execute(
                devices.insert(),
                [
                    dict(
                        id=f"{i:032x}",
                        account=account,
                        fingerprint=str(i),
                        issued=now,
                        device="other",
                        method="password",
                        verified=0,
                    )
                    for i in range(257)
                ],
            )
        self.assertEqual(self.client.get(path).status_code, 409)
        with self.store.engine.begin() as db:
            db.execute(
                sessions.update().where(sessions.c.fingerprint == "0").values(expires=1)
            )
        self.assertEqual(len(self.client.get(path).json()["others"]), 256)

    def test_only_the_reviewed_active_set_can_be_signed_out(self):
        self.login()
        other = self.issue("blue")
        first = self.issue("red")
        path = self.path + "sign-out-others"
        rows = self.client.get(self.path + "sessions").json()
        current = next(x["id"] for x in rows if x["current"])
        key = next(x["id"] for x in rows if not x["current"])

        def end(ids):
            return self.client.post(path, json={"sessions": ids})

        for ids in ([], [key, key], [None], [1], [key] * 257):
            self.assertEqual(end(ids).status_code, 422)
        self.assertEqual(end([current]).status_code, 409)
        self.assertEqual(
            self.client.post(
                path.replace("/red/", "/blue/"), json={"sessions": [key]}
            ).status_code,
            403,
        )
        second = self.issue("red")
        self.assertEqual(end([key]).status_code, 409)
        self.assertIsNotNone(self.store.resolve(first))
        rows = self.client.get(self.path + "sessions").json()
        reviewed = sorted(x["id"] for x in rows if not x["current"])
        self.assertEqual(len(reviewed), 2)
        result = end(reviewed)
        self.assertEqual(
            result.json(), {"product": "identity", "tenant": "red", "revoked": reviewed}
        )
        self.assertIn("no-store", result.headers["cache-control"])
        self.assertEqual(end(reviewed).status_code, 409)
        self.assertIsNone(self.store.resolve(first))
        self.assertIsNone(self.store.resolve(second))
        self.assertIsNotNone(self.store.resolve(other))
        self.assertEqual(
            [x["id"] for x in self.client.get(self.path + "sessions").json()], [current]
        )
        with self.store.engine.connect() as db:
            audit = db.scalars(
                select(events.c.reference).where(
                    events.c.tenant == "red",
                    events.c.action == "session.revoked",
                    events.c.actor == "member",
                )
            )
            self.assertEqual(sorted(audit), reviewed)

    def test_selection_requires_a_fresh_complete_review_and_preserves_the_rest(self):
        self.login()
        foreign = self.issue("blue")
        path = self.path + "sign-out-others"

        def listed():
            rows = self.client.get(self.path + "sessions").json()
            return {row["id"] for row in rows if not row["current"]}

        def submit(reviewed, selection):
            return self.client.post(
                path, json={"sessions": sorted(reviewed), "selected": selection}
            )

        first = self.issue("red")
        (key,) = listed()
        retained = self.issue("red")
        reviewed = listed()
        (other,) = reviewed - {key}
        current = next(
            x["id"]
            for x in self.client.get(self.path + "sessions").json()
            if x["current"]
        )
        blue = self.client.get(
            self.path.replace("red/", "blue/") + "sessions",
            headers={"authorization": "Bearer " + foreign},
        ).json()[0]["id"]
        for bad in (None, [], key, [key, key], [current], [blue], [None], [[key]]):
            self.assertEqual(submit(reviewed, bad).status_code, 422)
        self.assertEqual(submit({key}, [key]).status_code, 409)
        self.assertEqual(submit({key, blue}, [blue]).status_code, 409)
        self.assertEqual(submit({key, current}, [current]).status_code, 409)
        self.assertEqual(listed(), reviewed)
        self.assertIsNotNone(self.store.resolve(first))

        result = submit(reviewed, [key])
        self.assertEqual(
            result.json(), {"product": "identity", "tenant": "red", "revoked": [key]}
        )
        self.assertEqual(submit(reviewed, [other]).status_code, 409)
        self.assertEqual(listed(), {other})
        self.assertIsNone(self.store.resolve(first))
        self.assertIsNotNone(self.store.resolve(retained))
        self.assertIsNotNone(self.store.resolve(foreign))
        with self.store.engine.connect() as db:
            self.assertEqual(
                list(
                    db.scalars(
                        select(events.c.reference).where(
                            events.c.action == "session.revoked"
                        )
                    )
                ),
                [key],
            )

    def test_audit_failure_rolls_back_both_selected_revocations(self):
        from unittest.mock import patch
        from ithute_shared.security import routes

        self.login()
        tokens = [self.issue("red") for _ in range(3)]
        rows = self.client.get(self.path + "sessions").json()
        ids = sorted(x["id"] for x in rows if not x["current"])
        self.assertEqual(len(ids), 3)
        record = routes.record
        calls = []

        def fail_second(*args, **kwargs):
            calls.append(kwargs["reference"])
            if len(calls) == 2:
                raise RuntimeError("synthetic audit outage")
            return record(*args, **kwargs)

        with patch.object(routes, "record", side_effect=fail_second):
            with self.assertRaisesRegex(RuntimeError, "synthetic audit outage"):
                self.client.post(
                    self.path + "sign-out-others",
                    json={"sessions": ids, "selected": ids[:2]},
                )
        self.assertEqual(calls, ids[:2])
        self.assertTrue(all(self.store.resolve(token) for token in tokens))
        after = self.client.get(self.path + "sessions").json()
        self.assertEqual(sorted(x["id"] for x in after if not x["current"]), ids)
        with self.store.engine.connect() as db:
            self.assertIsNone(
                db.scalar(
                    select(events.c.reference).where(
                        events.c.action == "session.revoked"
                    )
                )
            )
