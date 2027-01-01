from dataclasses import replace
import time
from unittest import TestCase
from unittest.mock import Mock
from types import SimpleNamespace
from uuid import uuid4

from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from ithute_shared import ProductSession
from ithute_hosting import create_app
from ithute_hosting.projects import HostingProjectCreate
from ithute_hosting.service import Actor
from ithute_hosting.service import Hosting, Package, Placement, VerifiedDomain
from ithute_hosting.storage import Account, Audit, Base, HostingDatabase, HostingProject, Source


class HostingCases(TestCase):
    def setUp(self):
        engine = create_engine(
            "sqlite://",
            poolclass=StaticPool,
            connect_args={"check_same_thread": False},
            execution_options={"schema_translate_map": {"hosting": None}},
        )
        self.addCleanup(engine.dispose)
        Base.metadata.create_all(engine)
        self.sessions = sessionmaker(engine)
        self.first, self.other, self.user, self.node, self.domain = [
            uuid4() for _ in range(5)
        ]
        with self.sessions.begin() as db:
            db.add_all([Account(tenant_id=t) for t in (self.first, self.other)])
        self.plan = Package(
            self.first,
            uuid4(),
            "sample",
            "Test",
            True,
            1024,
            1000,
            512,
            2,
            2048,
            1,
            1024,
            2048,
        )
        self.zone = VerifiedDomain(self.first, self.domain, "example.invalid", True)
        self.place = Mock(return_value=Placement(self.first, self.node, "local", 90))
        self.service = Hosting(
            self.sessions,
            lambda tenant: self.plan,
            lambda tenant, key: self.zone,
            self.place,
            lambda value: "fixture:" + value[::-1],
        )

        self.observer = uuid4()

        async def verify(token):
            if token not in {"reader", "owner", "second", "manager_only", "observer"}:
                return None
            rights = set() if token == "manager_only" else {"hosting.read"}
            if token != "reader":
                rights.add("hosting.manage")
            tenant = self.other if token == "second" else self.first
            return ProductSession(
                "hosting",
                str(self.observer if token == "observer" else self.user),
                str(tenant),
                frozenset(rights),
                int(time.time()) + 120,
            )

        self.verify = verify
        self.client = self.enterContext(
            TestClient(create_app(verify=verify, service=self.service))
        )
        self.request = dict(
            name="My project",
            runtime="python",
            accept_hosting_rules=True,
            domain_id=str(self.domain),
            hostname="App.Example.Invalid.",
        )

    def call(self, path, body=None, token="owner", tenant=None, method=None):
        url = f"/api/v1/hosting/tenants/{tenant or self.first}/" + path
        return self.client.request(
            method or ("POST" if body else "GET"),
            url,
            json=body,
            headers={"Authorization": "Bearer " + token},
        )

    def create(self):
        response = self.call("projects", self.request)
        self.assertEqual(response.status_code, 201, response.text)
        self.assertEqual(response.json()["hostname"], "app.example.invalid")
        return response.json()["id"]

    def test_project_scope_and_lifecycle(self):
        self.assertEqual(self.call("projects", token="none").status_code, 401)
        self.assertEqual(self.call("projects", self.request, "reader").status_code, 403)
        self.assertEqual(self.call("projects", tenant=self.other).status_code, 403)
        self.assertFalse(self.place.called)
        key = self.create()
        self.assertEqual(self.call("projects", self.request).status_code, 409)
        self.assertEqual(
            self.call("projects", token="second", tenant=self.other).json()["items"], []
        )
        self.assertEqual(
            self.call(
                "projects/" + key,
                {"status": "suspended"},
                "second",
                self.other,
                "PATCH",
            ).status_code,
            404,
        )
        self.assertEqual(
            self.call(
                "projects/" + key, {"status": "suspended"}, method="PATCH"
            ).json()["status"],
            "suspended",
        )
        with self.sessions() as db:
            self.assertEqual(len(list(db.scalars(select(Audit)))), 2)

    def test_reviewed_project_status_and_exact_receipt(self):
        key = self.create()
        review = f"projects/status-review?project_id={key}&target_status=suspended"
        change = "projects/status-change"
        for token in ("reader", "manager_only"):
            self.assertEqual(self.call(review, token=token).status_code, 403)
        expected = self.call(review).json()
        self.assertEqual(expected["project_id"], key)
        self.assertEqual(expected["tenant_id"], str(self.first))
        self.assertEqual(expected["node_id"], str(self.node))
        self.assertEqual(expected["domain_id"], str(self.domain))
        self.assertEqual(expected["status"], "configured")
        self.assertEqual(expected["target_status"], "suspended")
        self.assertEqual(expected["history_count"], 1)
        self.assertEqual(expected["name"], "My project")
        self.assertEqual(expected["storage_mb"], 1024)
        receipt = f"projects/status-receipt?request_id={expected['request_id']}"
        self.assertEqual(self.call(receipt).status_code, 404)
        self.assertEqual(self.call(change, expected, token="observer").status_code, 403)
        self.assertEqual(self.call(change, expected, token="second", tenant=self.other).status_code, 403)
        self.assertEqual(self.call(change, dict(expected, storage_mb=1025)).status_code, 409)
        self.assertEqual(self.call(change, dict(expected, storage_mb=True)).status_code, 422)
        self.assertEqual(self.call(change, dict(expected, node_id=str(uuid4()))).status_code, 409)
        self.assertEqual(self.call(change, dict(expected, domain_id=str(uuid4()))).status_code, 409)
        calls = self.place.call_count
        # Suspension still works during a synthetic package outage.
        self.plan = replace(self.plan, hosting_enabled=False)
        saved = self.call(change, expected)
        self.assertEqual(saved.status_code, 200, saved.text)
        self.assertEqual(saved.json()["review"], expected)
        self.assertEqual(saved.json()["status"], "suspended")
        self.assertEqual(self.call(change, expected).status_code, 409)
        self.assertEqual(self.call(receipt, token="observer").status_code, 404)
        self.assertEqual(self.call(receipt, token="second", tenant=self.other).status_code, 404)
        self.assertEqual(self.call(receipt, token="reader").status_code, 403)
        recovered = self.call(receipt)
        self.assertEqual(recovered.status_code, 200, recovered.text)
        self.assertEqual(recovered.json(), saved.json())
        self.assertIn("no-store", recovered.headers["cache-control"])
        self.assertEqual(self.place.call_count, calls)
        self.assertEqual(self.call("usage").json()["hosted_projects"], 1)
        self.plan = replace(self.plan, hosting_enabled=False)
        resume = f"projects/status-review?project_id={key}&target_status=configured"
        self.assertEqual(self.call(resume).status_code, 402)
        self.plan = replace(self.plan, hosting_enabled=True)
        self.zone = replace(self.zone, verified=False)
        self.assertEqual(self.call(resume).status_code, 409)
        self.zone = replace(self.zone, verified=True)
        next_review = self.call(resume).json()
        self.assertEqual(next_review["history_count"], 2)
        # Existing legacy metadata changes invalidate the exact prior review.
        self.assertEqual(self.call("projects/" + key, {"health_path": "/ready"}, method="PATCH").status_code, 200)
        self.assertEqual(self.call(change, next_review).status_code, 409)
        self.assertEqual(self.call(receipt).status_code, 409)
        fresh = self.call(resume).json()
        self.assertEqual(self.call(change, fresh).json()["status"], "configured")
        self.assertEqual(self.call("usage").json()["hosted_projects"], 1)
        self.assertEqual(self.place.call_count, calls)
        with self.sessions() as db:
            events = list(db.scalars(select(Audit)))
            self.assertEqual(len(events), 4)
            self.assertEqual({str(e.id) for e in events if e.action == "hosting.project.status.reviewed"},
                             {expected["request_id"], fresh["request_id"]})

    def test_project_status_rejects_unassigned_or_ambiguous_creation(self):
        key = self.create()
        review = f"projects/status-review?project_id={key}&target_status=suspended"
        with self.sessions.begin() as db:
            row = db.scalars(select(HostingProject)).one()
            row.node_id = None
        self.assertEqual(self.call(review).status_code, 409)
        with self.sessions.begin() as db:
            row = db.scalars(select(HostingProject)).one()
            row.node_id = self.node
            original = db.scalars(select(Audit)).one()
            db.add(Audit(tenant_id=original.tenant_id, actor=original.actor,
                         action=original.action, resource=original.resource,
                         resource_id=original.resource_id, details=original.details))
        self.assertEqual(self.call(review).status_code, 409)
        self.assertEqual(self.call("projects").json()["items"][0]["status"], "configured")

    def test_domain_and_placement(self):
        self.assertEqual(
            self.call(
                "projects", dict(self.request, hostname="notexample.invalid")
            ).status_code,
            422,
        )
        self.assertEqual(
            self.call(
                "projects", dict(self.request, node_id=str(self.node))
            ).status_code,
            403,
        )
        self.zone = replace(self.zone, verified=False)
        self.assertEqual(self.call("projects", self.request).status_code, 409)
        self.zone = replace(self.zone, verified=True, tenant_id=self.other)
        self.assertEqual(self.call("projects", self.request).status_code, 404)
        self.assertFalse(self.place.called)

    def test_billing_refusals(self):
        self.assertEqual(
            self.call("projects", dict(self.request, memory_mb=2048)).status_code, 422
        )
        self.plan = replace(self.plan, hosting_enabled=False)
        self.assertEqual(self.call("projects", self.request).status_code, 402)
        self.plan = replace(self.plan, hosting_enabled=True, tenant_id=self.other)
        self.assertEqual(self.call("projects", self.request).status_code, 503)
        self.assertFalse(self.place.called)

    def test_reviewed_reservation_receipt_never_reissues_credentials(self):
        path = "databases/reservations"
        intent = dict(name="reviewed", engine="postgresql", storage_mb=512)
        query = path + "/receipt?name=reviewed&engine=postgresql&storage_mb=512"
        for token in ("reader", "manager_only"):
            self.assertEqual(self.call(path, intent, token=token).status_code, 403)
            self.assertEqual(self.call(query, token=token).status_code, 403)
        self.assertEqual(self.call(query).status_code, 404)
        self.assertEqual(self.call(path, dict(intent, storage_mb=True)).status_code, 422)
        self.assertEqual(self.call(path, dict(intent, name="Review ED")).status_code, 422)
        self.assertEqual(self.call(path, dict(intent, node_id=str(self.node))).status_code, 422)
        result = self.call(path, intent)
        self.assertEqual(result.status_code, 200, result.text)
        row = result.json()
        self.assertEqual(row["status"], "queued")
        self.assertTrue(row["password"])
        self.assertIn("no-store", result.headers["cache-control"])
        calls = self.place.call_count
        self.place.side_effect = OSError("unavailable")
        self.plan = replace(self.plan, hosting_enabled=False)
        got = self.call(query)
        self.assertEqual(got.status_code, 200, got.text)
        self.assertEqual(got.json(), {
            key: row[key] for key in
            ("id", "tenant_id", "node_id", "project_id", "engine", "database_name", "storage_mb", "status")
        })
        self.assertNotIn(row["password"], got.text)
        self.assertNotIn("username", got.json())
        self.assertEqual(self.call(query, token="observer").status_code, 404)
        self.assertEqual(self.call(query, token="second", tenant=self.other).status_code, 404)
        self.assertEqual(self.call(query.replace("512", "513")).status_code, 409)
        self.assertEqual(self.call(query + "&project_id=" + str(uuid4())).status_code, 409)
        self.assertEqual(self.place.call_count, calls)
        with self.sessions() as db:
            self.assertEqual(len(list(db.scalars(select(HostingDatabase)))), 1)
            self.assertEqual(len(list(db.scalars(select(Audit)))), 1)
        with self.sessions.begin() as db:
            event = db.scalar(select(Audit))
            event.details = "{}"
        self.assertEqual(self.call(query).status_code, 409)

    def test_reviewed_reservation_licence_cannot_grant_or_bypass_roles(self):
        # Product tests depend only on the public access policy contract.
        # The actual expired ProductLicenses composition is exercised in the
        # isolated Hosting browser acceptance, together with this same denial.
        app = create_app(verify=self.verify, service=self.service)
        calls = []
        def deny(tenant, permission):
            calls.append((tenant, permission))
            return False
        app.state.access.licenses = SimpleNamespace(permits=deny)
        with TestClient(app) as client:
            headers = {"Authorization": "Bearer owner"}
            path = f"/api/v1/hosting/tenants/{self.first}/databases/reservations"
            self.assertEqual(client.post(path, headers=headers, json={
                "name": "reviewed", "engine": "postgresql", "storage_mb": 512,
            }).status_code, 403)
            self.assertEqual(client.get(path + "/receipt", headers=headers, params={
                "name": "reviewed", "engine": "postgresql", "storage_mb": 512,
            }).status_code, 403)
        self.assertTrue(calls)
        self.assertTrue(all(tenant == str(self.first) and permission in
                            {"hosting.read", "hosting.manage"} for tenant, permission in calls))
        self.assertFalse(self.place.called)
        with self.sessions() as db:
            self.assertEqual(list(db.scalars(select(HostingDatabase))), [])
            self.assertEqual(list(db.scalars(select(Audit))), [])

    def test_usage_and_database_queue(self):
        key = self.create()
        request = dict(engine="postgresql", project_id=key, name="orders")
        result = self.call("databases", request)
        self.assertEqual(result.status_code, 201, result.text)
        password = result.json()["password"]
        self.assertEqual(result.json()["status"], "queued")
        self.assertEqual(self.place.call_args.kwargs["preferred_node_id"], self.node)
        self.assertNotIn(password, self.call("databases").text)
        self.assertIn("no-store", result.headers["cache-control"])
        with self.sessions.begin() as db:
            self.assertNotEqual(
                db.scalar(select(HostingDatabase)).encrypted_password, password
            )
            for tenant, status in (
                (self.first, "ready"),
                (self.first, "failed"),
                (self.other, "ready"),
            ):
                db.add(
                    Source(
                        tenant_id=tenant,
                        source_type="zip",
                        size_bytes=77,
                        status=status,
                    )
                )
        self.assertEqual(
            self.call("usage").json(),
            dict(
                hosted_projects=1,
                hosting_storage_bytes=2**30,
                hosting_database_count=1,
                hosting_database_storage_bytes=2**30,
                hosting_source_storage_bytes=77,
            ),
        )
        self.assertEqual(
            self.call("databases", dict(request, name="orders2")).status_code, 402
        )
        self.plan = replace(
            self.plan, allow_metered_overages=True, overage_database_minor=3
        )
        self.assertEqual(
            self.call("databases", dict(request, name="orders2")).status_code, 402
        )
        self.plan = replace(self.plan, overage_database_storage_gb_minor=3)
        self.assertEqual(
            self.call("databases", dict(request, name="orders2")).status_code, 201
        )

    def test_usage_groups_resources_before_combining_totals(self):
        from ithute_hosting.metering import hosting_usage, project_usage

        self.plan = replace(self.plan, hosting_database_limit=3)
        key = self.create()
        response = self.call("projects", dict(
            name="Second project", runtime="static", storage_mb=256,
            accept_hosting_rules=True,
        ))
        self.assertEqual(response.status_code, 201)
        for index, mb in enumerate((128, 256, 512)):
            request = dict(
                engine="postgresql", project_id=key, name=f"orders{index}", storage_mb=mb
            )
            result = self.call("databases", request)
            self.assertEqual(result.status_code, 201)
        change = {k: result.json()[k] for k in (
            "id", "node_id", "project_id", "engine", "database_name", "storage_mb"
        )}
        self.assertEqual(self.call("databases/cancel", change).status_code, 200)
        self.assertEqual(
            self.call("projects/" + key, {"status": "suspended"}, method="PATCH")
            .json()["status"],
            "suspended",
        )
        with self.sessions.begin() as db:
            for kind, state, size in (
                ("zip", "uploading", 21), ("zip", "ready", 31),
                ("zip", "building", 41), ("zip", "failed", 51), ("git", "ready", 61),
            ):
                db.add(Source(
                    tenant_id=self.first, source_type=kind, size_bytes=size, status=state
                ))
        result = self.call("usage", token="reader")
        self.assertEqual(result.status_code, 200)
        self.assertIn("no-store", result.headers["cache-control"])
        self.assertEqual(result.json(), dict(
            hosted_projects=2, hosting_storage_bytes=1280 * 1024**2,
            hosting_database_count=2, hosting_database_storage_bytes=384 * 1024**2,
            hosting_source_storage_bytes=93,
        ))
        self.assertEqual(self.call("usage", tenant=self.other).status_code, 403)
        with self.sessions() as db:
            self.assertEqual(project_usage(db, self.first, HostingProject), (2, 1280))
            # Existing adapters still count all reservations unless explicitly opted out.
            legacy = hosting_usage(db, self.first, HostingDatabase, Source)
            self.assertEqual(legacy, dict(
                database_count=3, database_storage_bytes=896 * 1024**2,
                source_storage_bytes=93,
            ))

    def test_cancellation_requires_intact_creation_evidence(self):
        import json
        from unittest.mock import patch

        request = dict(engine="postgresql", project_id=self.create(), name="history")
        self.assertEqual(self.call("databases", request).status_code, 201)
        row = self.call("databases").json()["items"][0]
        change = {
            key: row[key]
            for key in (
                "id",
                "node_id",
                "project_id",
                "engine",
                "database_name",
                "storage_mb",
            )
        }
        usage = self.call("usage").json()
        query = select(Audit).where(Audit.action == "hosting.database.create")
        with self.sessions() as db:
            creation = db.scalars(query).one()
            details = json.loads(creation.details)
            original = {
                key: getattr(creation, key)
                for key in ("actor", "tenant_id", "resource", "resource_id", "details")
            }

        def unchanged():
            self.assertEqual(self.call("usage").json(), usage)
            with self.sessions() as db:
                pending = db.scalars(select(HostingDatabase)).one()
                self.assertEqual(pending.status, "queued")
                self.assertIsNone(pending.completed_at)
                self.assertNotIn(
                    "hosting.database.cancelled", db.scalars(select(Audit.action))
                )

        def refused():
            response = self.call("databases/cancel", change)
            self.assertEqual(response.status_code, 409)
            self.assertNotIn("private-value", response.text)
            unchanged()

        for key, wrong in [
            ("actor", uuid4()),
            ("tenant_id", self.other),
            ("resource", "other"),
            ("resource_id", uuid4()),
            ("details", "private-value"),
            ("details", "[]"),
            ("details", '{"node_id":"elsewhere",' + original["details"][1:]),
            (
                "details",
                json.dumps({**details, "storage_mb": float(row["storage_mb"])}),
            ),
            ("details", json.dumps({**details, "database_name": "elsewhere"})),
            ("details", json.dumps({**details, "project_id": None})),
            ("details", json.dumps({**details, "node_id": str(uuid4())})),
        ]:
            with self.subTest(field=key):
                with self.sessions.begin() as db:
                    setattr(db.scalars(query).one(), key, wrong)
                refused()
                with self.sessions.begin() as db:
                    setattr(db.scalars(query).one(), key, original[key])

        with self.sessions.begin() as db:
            db.scalars(select(HostingProject)).one().node_id = uuid4()
        refused()
        with self.sessions.begin() as db:
            db.scalars(select(HostingProject)).one().node_id = self.node

        for action in ("hosting.database.create", "hosting.database.ready"):
            with self.sessions.begin() as db:
                duplicate = Audit(**original, action=action)
                db.add(duplicate)
                db.flush()
                duplicate_id = duplicate.id
            refused()
            with self.sessions.begin() as db:
                db.delete(db.get(Audit, duplicate_id))

        def fail(db, *_):
            db.flush()
            raise RuntimeError("audit unavailable")

        with patch("ithute_hosting.service.database_audit", side_effect=fail):
            with self.assertRaisesRegex(RuntimeError, "audit unavailable"):
                self.call("databases/cancel", change)
        unchanged()
        self.assertEqual(self.call("databases/cancel", change).status_code, 200)
        self.assertEqual(self.call("usage").json()["hosting_database_count"], 0)

    def test_cancel_receipt_requires_owner_grants_history_and_no_external_plan(self):
        from datetime import timedelta

        result = self.call("databases", dict(engine="postgresql", name="waiting"))
        self.assertEqual(result.status_code, 201)
        row = self.call("databases").json()["items"][0]
        change = {k: row[k] for k in (
            "id", "node_id", "project_id", "engine", "database_name", "storage_mb"
        )}
        path = "databases/cancel/status?id=" + row["id"]
        for token in ("reader", "manager_only"):
            self.assertEqual(self.call(path, token=token).status_code, 403)
        self.assertEqual(self.call(path, token="second", tenant=self.other).status_code, 404)
        self.assertEqual(self.call(path, token="owner", tenant=self.other).status_code, 403)
        for omitted in ("hosting.read", "hosting.manage"):
            self.client.app.state.access.licenses = Mock(
                permits=Mock(side_effect=lambda tenant, permission: permission != omitted)
            )
            self.assertEqual(self.call(path).status_code, 403)
        self.client.app.state.access.licenses = None
        expected = dict(change, tenant_id=str(self.first))
        self.assertEqual(self.call(path).json(), dict(expected, status="queued"))
        with self.sessions.begin() as db:
            queued = db.scalars(select(HostingDatabase)).one()
            queued.node_id = None
        self.assertEqual(self.call(path).status_code, 409)
        with self.sessions.begin() as db:
            db.scalars(select(HostingDatabase)).one().node_id = self.node
        self.assertEqual(self.call("databases/cancel", change).status_code, 200)
        offline = Mock(side_effect=AssertionError("Receipt called provider"))
        with TestClient(create_app(
            verify=self.verify, service=replace(self.service, billing=offline),
        )) as client:
            for _ in range(2):
                receipt = client.get(
                    f"/api/v1/hosting/tenants/{self.first}/" + path,
                    headers={"Authorization": "Bearer owner"},
                )
                self.assertEqual(receipt.status_code, 200)
                self.assertIn("no-store", receipt.headers["cache-control"])
                self.assertEqual(receipt.json(), dict(expected, status="cancelled"))
        offline.assert_not_called()
        original = self.user
        self.user = uuid4()
        self.assertEqual(self.call(path).status_code, 404)
        self.user = original
        event = select(Audit).where(Audit.action == "hosting.database.cancelled")
        with self.sessions() as db:
            recorded = db.scalars(event).one()
            changes = [
                ("actor", uuid4()), ("details", "{}"),
                ("action", "hosting.database.ready"),
                ("recorded_at", recorded.recorded_at + timedelta(seconds=1)),
            ]
        for field, value in changes:
            with self.subTest(field=field):
                with self.sessions.begin() as db:
                    saved = db.scalars(event).one()
                    key, previous = saved.id, getattr(saved, field)
                    setattr(saved, field, value)
                self.assertEqual(self.call(path).status_code, 409)
                with self.sessions.begin() as db:
                    setattr(db.get(Audit, key), field, previous)
        self.assertEqual(self.call(path).json(), dict(expected, status="cancelled"))
        with self.sessions.begin() as db:
            self.assertEqual(len(db.scalars(select(Audit)).all()), 2)
            db.delete(db.scalars(event).one())
        self.assertEqual(self.call(path).status_code, 409)

    def test_cancel_unclaimed_request_only(self):
        request = dict(engine="postgresql", project_id=self.create(), name="pending")
        result = self.call("databases", request)
        self.assertEqual(result.status_code, 201)
        row = self.call("databases").json()["items"][0]
        change = {k: row[k] for k in (
            "id", "node_id", "project_id", "engine", "database_name", "storage_mb"
        )}
        path = "databases/cancel"
        self.assertEqual(self.call(path, change, "reader").status_code, 403)
        # An unrelated package fails closed before lookup. With a valid second
        # package the original reservation must still be invisible.
        self.assertEqual(self.call(path, change, "second", self.other).status_code, 503)
        self.plan = replace(self.plan, tenant_id=self.other)
        self.assertEqual(self.call(path, change, "second", self.other).status_code, 404)
        self.plan = replace(self.plan, tenant_id=self.first)
        with TestClient(create_app(
            verify=self.verify,
            service=replace(self.service, billing=Mock(side_effect=TimeoutError("private fixture"))),
        )) as offline:
            denied = offline.post(
                f"/api/v1/hosting/tenants/{self.first}/databases/cancel",
                headers={"Authorization": "Bearer owner"}, json=change,
            )
            self.assertEqual(denied.status_code, 503)
            self.assertNotIn("private fixture", denied.text)
        owner = self.user
        self.user = uuid4()
        self.assertEqual(self.call(path, change).status_code, 404)
        self.user = owner
        for stale in (dict(project_id=None), dict(node_id=str(uuid4())), dict(engine="mysql"),
                      dict(storage_mb=2048), dict(database_name="other")):
            self.assertEqual(self.call(path, {**change, **stale}).status_code, 409)
        self.assertEqual(self.call(path, dict(change, status="cancelled")).status_code, 422)
        self.plan = replace(self.plan, hosting_enabled=False)
        self.assertEqual(self.call(path, change).status_code, 402)
        self.plan = replace(self.plan, hosting_enabled=True)
        from datetime import datetime, timezone
        with self.sessions.begin() as db:
            db.scalar(select(HostingDatabase)).claimed_at = datetime.now(timezone.utc)
        self.assertEqual(self.call(path, change).status_code, 409)
        with self.sessions.begin() as db:
            db.scalar(select(HostingDatabase)).claimed_at = None
        self.assertEqual(self.call("usage").json()["hosting_database_count"], 1)
        receipt = self.call(path, change)
        self.assertEqual(receipt.status_code, 200, receipt.text)
        self.assertEqual(receipt.json()["status"], "cancelled")
        self.assertEqual(receipt.json()["id"], change["id"])
        self.assertNotIn(result.json()["password"], receipt.text)
        self.assertEqual(self.call(path, change).status_code, 409)
        totals = self.call("usage").json()
        self.assertEqual(totals["hosting_database_count"], 0)
        self.assertEqual(totals["hosting_database_storage_bytes"], 0)
        with self.sessions.begin() as db:
            self.assertEqual(db.scalar(select(HostingDatabase)).status, "cancelled")
            actions = list(db.scalars(select(Audit.action)))
            self.assertEqual(actions.count("hosting.database.cancelled"), 1)
        self.assertEqual(self.call("databases", request).status_code, 409)
        self.assertEqual(self.call("databases", dict(request, name="replacement")).status_code, 201)

    def test_unplaced_restore_stays_isolated(self):
        key = self.create()
        path = "projects/" + key
        with self.sessions.begin() as db:
            row = db.scalar(select(HostingProject))
            row.node_id = None
            row.status = "suspended"
        self.place.reset_mock()
        for change in ({"status": "configured"}, {"health_path": "/changed"}):
            self.assertEqual(self.call(path, change, method="PATCH").status_code, 409)
        request = dict(engine="postgresql", project_id=key, name="blocked")
        self.assertEqual(self.call("databases", request).status_code, 409)
        self.assertEqual(self.call("databases").json()["items"], [])
        self.place.assert_not_called()
        with self.sessions.begin() as db:
            project = db.scalar(select(HostingProject))
            self.assertEqual((project.status, project.health_path), ("suspended", "/"))
            self.assertEqual(
                list(db.scalars(select(Audit.action))), ["hosting.project.create"]
            )

    def test_resume_and_preview_require_current_approval(self):
        key = self.create()
        path = "projects/" + key
        preview = path + "/deployment-preview"
        image = {"image_ref": "ghcr.io/ithute-stak/hosted-test@sha256:" + "a" * 64}
        plan = self.plan
        self.plan = replace(plan, hosting_enabled=False)
        self.assertEqual(self.call(preview, image).status_code, 402)
        # Suspending a project remains possible without an enabled package.
        self.assertEqual(
            self.call(path, {"status": "suspended"}, method="PATCH").status_code, 200
        )
        self.place.reset_mock()
        request = dict(engine="postgresql", project_id=key, name="blocked")

        def resume(token="owner"):
            return self.call(
                path, {"status": "configured"}, token, method="PATCH"
            ).status_code

        self.assertEqual(resume("reader"), 403)
        self.assertEqual(resume(), 402)
        self.plan = replace(plan, tenant_id=self.other)
        self.assertEqual(resume(), 503)
        self.plan = replace(plan, hosting_memory_mb_per_project=128)
        self.assertEqual(resume(), 402)
        self.plan = replace(plan, hosting_storage_mb=512)
        self.assertEqual(resume(), 402)
        self.plan = replace(plan, included_hosted_projects=1, hosting_storage_mb=1024)
        self.assertEqual(self.call("databases", request).status_code, 409)
        original = self.zone
        self.zone = replace(original, verified=False)
        self.assertEqual(resume(), 409)
        self.zone = replace(original, ascii_name="changed.invalid")
        self.assertEqual(resume(), 409)
        self.zone = replace(original, tenant_id=self.other)
        self.assertEqual(resume(), 404)
        with self.sessions.begin() as db:
            self.assertEqual(db.scalar(select(HostingProject.status)), "suspended")
            self.assertEqual(len(list(db.scalars(select(Audit)))), 2)
        self.zone = original
        self.assertEqual(resume(), 200)
        self.assertTrue(self.call(preview, image).json()["preview_only"])
        self.place.assert_not_called()

    def test_direct_project_update_rejects_missing_required_settings(self):
        from uuid import UUID

        from fastapi import HTTPException
        from ithute_hosting.projects import HostingProjectUpdate

        path = "projects/" + self.create()
        # Exercise the product service itself as well as its HTTP adapter.
        project_id = UUID(path.split("/")[-1])
        for field in ("source_branch", "health_path", "container_port", "status"):
            with self.subTest(field=field):
                with self.sessions() as db:
                    with self.assertRaises(HTTPException) as denied:
                        self.service.projects().update(
                            db,
                            self.first,
                            project_id,
                            HostingProjectUpdate(**{field: None}),
                            Actor(self.user),
                        )
                    self.assertEqual(denied.exception.status_code, 422)
                    db.rollback()
                self.assertEqual(
                    self.call(path, {field: None}, method="PATCH").status_code, 422
                )
        with self.sessions() as db:
            stored = db.get(HostingProject, project_id)
            self.assertEqual(
                (
                    stored.source_branch,
                    stored.health_path,
                    stored.container_port,
                    stored.status,
                ),
                ("main", "/", 8080, "configured"),
            )
            self.assertEqual(
                list(db.scalars(select(Audit.action))), ["hosting.project.create"]
            )

        # Explicitly clearing the optional repository remains supported.
        with self.sessions() as db:
            result = self.service.projects().update(
                db,
                self.first,
                project_id,
                HostingProjectUpdate(
                    source_repository="https://example.invalid/project.git"
                ),
                Actor(self.user),
            )
            self.assertEqual(
                result["source_repository"], "https://example.invalid/project.git"
            )
        with self.sessions() as db:
            result = self.service.projects().update(
                db,
                self.first,
                project_id,
                HostingProjectUpdate(source_repository=None, health_path="/health"),
                Actor(self.user),
            )
            self.assertIsNone(result["source_repository"])
            self.assertEqual(result["health_path"], "/health")
            self.assertEqual(result["container_port"], 8080)

    def test_resume_provider_outages_keep_project_suspended(self):
        path = "projects/" + self.create()
        response = self.call(path, {"status": "suspended"}, method="PATCH")
        self.assertEqual(response.status_code, 200)
        for provider in ("billing", "resolve_domain"):
            fail = Mock(side_effect=TimeoutError("sensitive outage"))
            offline = replace(self.service, **{provider: fail})
            with TestClient(create_app(verify=self.verify, service=offline)) as client:
                result = client.patch(
                    f"/api/v1/hosting/tenants/{self.first}/" + path,
                    headers={"Authorization": "Bearer owner"},
                    json={"status": "configured"},
                )
                self.assertEqual(result.status_code, 503)
                self.assertNotIn("sensitive outage", result.text)
                fail.assert_called_once()
        with self.sessions.begin() as db:
            self.assertEqual(db.scalar(select(HostingProject.status)), "suspended")
            self.assertEqual(len(list(db.scalars(select(Audit)))), 2)

    def test_preview_only(self):
        key = self.create()
        path = f"projects/{key}/deployment-preview"
        self.assertEqual(
            self.call(path, dict(image_ref="other:latest")).status_code, 422
        )
        image = "ghcr.io/ithute-stak/hosted-test@sha256:" + "a" * 64
        self.assertTrue(self.call(path, dict(image_ref=image)).json()["preview_only"])
        self.assertEqual(
            self.call("projects").json()["items"][0]["status"], "configured"
        )
        self.zone = replace(self.zone, verified=False)
        self.assertEqual(self.call(path, dict(image_ref=image)).status_code, 409)

    def test_server_allocation_participates_in_project_transaction(self):
        server = uuid4()
        allocate = Mock(side_effect=RuntimeError("simulated allocation failure"))
        place = Mock(
            return_value=(
                Placement(self.first, self.node, "local", 90),
                {
                    "infrastructure_server_id": str(server),
                    "score": 90,
                    "location": {"server_region": "local", "region_match": True},
                },
            )
        )
        projects = replace(self.service.projects(), allocate=allocate, place=place)
        payload = HostingProjectCreate(**self.request)
        with self.sessions() as db:
            with self.assertRaises(RuntimeError):
                projects.create(db, self.first, payload, Actor(self.user))
            db.rollback()
            self.assertEqual(projects.listing(db, self.first)["items"], [])
            allocate.assert_called_once_with(
                db, tenant_id=self.first, server_id=server, actor_user_id=self.user
            )
            allocate.side_effect = None
            created = projects.create(db, self.first, payload, Actor(self.user))
            self.assertEqual(created["node_id"], str(self.node))
            self.assertEqual(allocate.call_count, 2)
