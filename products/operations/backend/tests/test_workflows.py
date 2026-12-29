from datetime import timedelta
from unittest import TestCase
from uuid import uuid4, UUID
from time import time
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool
from ithute_shared import ProductSession
from ithute_operations import create_app
from ithute_operations.storage import Account, Base, Audit
from ithute_operations.service import Operations, Observation, Policy, now
from ithute_operations.reports import service_health
from ithute_operations.backups import drill_history
from ithute_operations.telemetry import runtime_report


class Cases(TestCase):
    def setUp(self):
        engine = create_engine(
            "sqlite://",
            connect_args={"check_same_thread": False},
            poolclass=StaticPool,
            execution_options={"schema_translate_map": {"operations": None}},
        )
        Base.metadata.create_all(engine)
        self.sessions = sessionmaker(engine)
        self.tenant, self.other, user = uuid4(), uuid4(), uuid4()
        with self.sessions.begin() as db:
            db.add_all(Account(tenant_id=t) for t in [self.tenant, self.other])
        policy = Policy(
            backup_max_age_seconds=3600,
            backup_require_offsite=True,
            backup_offsite_max_age_seconds=7200,
            operations_slo_target=0.99,
        )
        service = Operations(self.sessions, lambda *_: self.sample, policy)

        async def verify(token):
            if token not in ("owner", "reader", "other"):
                return None
            rights = {"operations.read"}
            if token != "reader":
                rights.update(
                    {"operations.manage", "operations.collect", "operations.review"}
                )
            return ProductSession(
                "operations",
                str(user),
                str(self.other if token == "other" else self.tenant),
                frozenset(rights),
                int(time()) + 120,
            )

        self.client = self.enterContext(
            TestClient(create_app(verify=verify, service=service))
        )
        self.client.headers["Authorization"] = "Bearer owner"
        self.prefix = f"/api/v1/operations/tenants/{self.tenant}/servers"
        self.payload = dict(
            hostname="Node.Example.Invalid.", name="Node", roles=["mail", "application"]
        )
        result = self.client.post(self.prefix, json=self.payload)
        self.assertEqual(result.status_code, 201, result.text)
        self.url = self.prefix + "/" + result.json()["id"]
        stamp = now() - timedelta(seconds=15)
        self.sample = Observation(
            tenant_id=self.tenant,
            server_id=UUID(result.json()["id"]),
            observed_at=stamp,
            cpu=22,
            memory=37,
            disks=[50, 64],
            docker_installed=True,
            docker_reachable=True,
            backup_finished=stamp,
            backup_success=True,
            repository_healthy=True,
            offsite_checked=stamp,
            offsite_healthy=True,
            availability_7d=0.999,
            applications={"imail": "ok", "hosting": "ok"},
        )

    def collect(self, **updates):
        self.sample = self.sample.model_copy(update=updates)
        return self.client.post(self.url + "/refresh")

    def incidents(self):
        return self.client.get(self.url + "/incidents").json()

    def test_thresholds(self):
        path = self.prefix.removesuffix("/servers") + "/thresholds"
        params = {"hostname": self.payload["hostname"]}
        before = self.client.get(path, params=params).json()
        self.assertEqual(before["revision"], 0)
        changes = dict(
            server_id=before["server_id"], hostname=before["hostname"], revision=0,
            previous=before["limits"], limits=dict(before["limits"], disk_alert_percent=60),
        )
        for extra in ({"disk_alert_percent": True}, {"offline_alert_minutes": 1},
                      {"disk_alert_percent": 101}, {"status": "disabled"}):
            invalid = dict(changes, limits={**changes["limits"], **extra})
            self.assertEqual(self.client.post(path, json=invalid).status_code, 422)
        for change in ({"server_id": str(uuid4())}, {"previous": changes["limits"]}):
            self.assertEqual(self.client.post(path, json={**changes, **change}).status_code, 409)
        for token, target, status in (
            ("reader", path, 403), ("other", path, 403),
            ("other", path.replace(str(self.tenant), str(self.other)), 404),
        ):
            response = self.client.post(target, json=changes, headers={"Authorization": "Bearer " + token})
            self.assertEqual(response.status_code, status)
        self.assertEqual(self.client.get(path, params=params).json(), before)
        saved = self.client.post(path, json=changes)
        self.assertEqual(saved.json(), {**before, "revision": 1, "limits": changes["limits"]})
        self.assertEqual(self.client.post(path, json=changes).status_code, 409)
        self.assertEqual(self.incidents(), [])
        self.assertEqual(self.collect().status_code, 200)
        self.assertIn("disk_pressure", [i["code"] for i in self.incidents()])
        self.assertEqual(self.client.patch(self.url, json=before["limits"]).status_code, 200)
        self.assertEqual(self.client.post(path, json=changes).status_code, 409)
        self.assertEqual(self.client.get(path, params=params).json()["revision"], 2)
        with self.sessions() as db:
            self.assertEqual(list(db.scalars(select(Audit.action))).count("thresholds.update"), 1)

    def test_registration(self):
        self.assertEqual(self.client.get(self.url).json()["status"], "unknown")
        self.assertEqual(
            self.client.post(
                self.prefix, json=dict(self.payload, hostname="node.example.invalid")
            ).status_code,
            409,
        )
        self.assertEqual(
            self.client.patch(self.url, json={"roles": ["invalid"]}).status_code, 422
        )
        self.assertEqual(
            self.client.patch(self.url, json={"cpu_alert_percent": None}).status_code,
            422,
        )
        self.assertEqual(self.collect().json()["status"], "healthy")
        self.assertEqual(
            self.client.patch(self.url, json={"disk_alert_percent": 64}).status_code,
            200,
        )
        self.assertEqual(self.collect().json()["status"], "critical")
        self.assertEqual(self.incidents()[0]["code"], "disk_pressure")

    def test_acknowledge_and_recovery(self):
        self.collect(applications={"imail": "degraded"})
        link = self.url + "/incidents/" + self.incidents()[0]["id"] + "/acknowledge"
        for _ in range(2):
            self.assertEqual(self.client.post(link).status_code, 200)
        self.assertEqual(
            self.collect(observed_at=now(), applications={}).json()["status"],
            "attention",
        )
        self.assertEqual(
            self.client.get(self.url).json()["unresolved"], ["application.imail"]
        )
        self.assertEqual(self.incidents()[0]["status"], "acknowledged")
        self.collect(observed_at=now(), applications={"imail": "down"})
        self.assertEqual(self.incidents()[0]["status"], "open")
        self.collect(observed_at=now(), applications={"imail": "ok"})
        self.assertEqual(self.incidents()[0]["status"], "resolved")
        self.assertEqual(self.client.post(link).status_code, 409)
        with self.sessions() as db:
            actions = list(db.scalars(select(Audit.action)))
            self.assertEqual(actions.count("incident.acknowledge"), 1)
            self.assertIn("incident.escalate", actions)

    def test_offsite_and_slo(self):
        result = self.collect(offsite_checked=None, availability_7d=0.98).json()
        self.assertFalse(result["backup"]["healthy"])
        self.assertEqual(
            {a["code"] for a in result["alerts"]}, {"backup_unhealthy", "slo_breached"}
        )
        self.collect(
            observed_at=now(),
            offsite_checked=now() - timedelta(seconds=1),
            availability_7d=None,
        )
        self.assertEqual(
            {i["code"] for i in self.incidents() if i["status"] == "open"},
            {"slo_breached"},
        )

    def test_stale_agent(self):
        stamp = now() - timedelta(hours=2)
        self.collect(
            observed_at=stamp, backup_finished=stamp, offsite_checked=stamp, cpu=95
        )
        self.collect(observed_at=stamp + timedelta(minutes=5), cpu=20)
        self.assertEqual(
            {i["code"] for i in self.incidents() if i["status"] == "open"},
            {"agent_offline", "cpu_high", "backup_unhealthy"},
        )

    def test_observations(self):
        for _ in range(2):
            self.assertEqual(self.collect().status_code, 200)
        self.assertEqual(self.collect(cpu=99).status_code, 409)
        self.assertEqual(
            self.collect(observed_at=now() - timedelta(seconds=30)).status_code, 409
        )
        self.assertEqual(
            self.collect(observed_at=now() + timedelta(hours=1)).status_code, 409
        )
        self.assertEqual(self.collect(tenant_id=self.other).status_code, 503)
        self.assertEqual(
            self.collect(tenant_id=self.tenant, server_id=uuid4()).status_code, 503
        )
        self.assertEqual(len(self.client.get(self.url + "/history").json()), 1)

    def test_tenants(self):
        self.client.headers["Authorization"] = "Bearer reader"
        self.assertEqual(self.collect().status_code, 403)
        self.assertEqual(
            self.client.patch(self.url, json={"name": "Other"}).status_code, 403
        )
        self.client.headers["Authorization"] = "Bearer other"
        self.assertEqual(self.client.get(self.url).status_code, 403)
        other = self.url.replace(str(self.tenant), str(self.other))
        for suffix in ("", "/incidents", "/history", "/reviews"):
            self.assertEqual(self.client.get(other + suffix).status_code, 404)
        self.assertEqual(self.client.post(other + "/refresh").status_code, 404)

    def test_review_only(self):
        path = self.url + "/reviews/" + str(uuid4())

        def review(unit):
            return self.client.put(
                path, json=dict(kind="service.restart", payload=dict(unit=unit))
            )

        self.assertEqual(review("sshd").status_code, 409)
        for _ in range(2):
            self.assertEqual(
                review("fixture").json(), {"status": "pending", "executed": False}
            )
        self.assertEqual(review("different").status_code, 409)
        rows = self.client.get(self.url + "/reviews").json()
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["payload"], {"unit": "fixture.service"})

    def test_reports(self):
        self.assertEqual(
            drill_history(["invalid", '{"id":1}', '{"id":2}'], 1), [{"id": 2}]
        )
        self.assertEqual(service_health(lambda _: None)["status"], "degraded")
        self.assertEqual(service_health(lambda _: 1)["status"], "ok")
        self.assertEqual(
            runtime_report(lambda k: None, lambda *k: None, lambda k: {})[
                "container_count"
            ],
            0,
        )
