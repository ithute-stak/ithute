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
from ithute_operations.storage import Account, Base, Audit, Server, Sample, Incident, Review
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
        self.user = user
        self.peer = uuid4()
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
            if token not in ("owner", "reader", "other", "peer"):
                return None
            rights = {"operations.read"}
            if token != "reader":
                rights.update(
                    {"operations.manage", "operations.collect", "operations.review"}
                )
            return ProductSession(
                "operations",
                str(self.peer if token == "peer" else user),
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

    def test_reviewed_incident_is_bound_to_displayed_state_and_actor(self):
        path = self.prefix.removesuffix("/servers") + "/incident-review"
        params = {"hostname": self.payload["hostname"]}
        self.assertEqual(self.client.get(path, params=params).json(), [])
        self.assertEqual(self.collect(disks=[99]).status_code, 200)
        response = self.client.get(path, params=params)
        self.assertIn("no-store", response.headers["cache-control"])
        review, = response.json()
        self.assertEqual(review["code"], "disk_pressure")
        self.assertEqual(review["revision"], 1)
        for field, value, status in (
            ("tenant_id", str(self.other), 403),
            ("server_id", str(uuid4()), 409),
            ("incident_id", str(uuid4()), 409),
            ("hostname", "unknown.invalid", 409),
            ("code", "other", 409),
            ("message", "different", 409),
            ("severity", "different", 409),
            ("revision", 2, 409),
            ("revision", True, 422),
            ("actor", str(uuid4()), 422),
        ):
            result = self.client.post(path, json={**review, field: value})
            self.assertEqual(result.status_code, status)
        for token in ("reader", "other"):
            headers = {"Authorization": "Bearer " + token}
            self.assertEqual(self.client.post(path, json=review, headers=headers).status_code, 403)
        self.assertEqual(self.client.get(path.replace(str(self.tenant), str(self.other)),
            params=params, headers={"Authorization":"Bearer other"}).status_code, 404)
        saved = self.client.post(path, json=review)
        self.assertEqual(saved.status_code, 200)
        receipt = saved.json()
        self.assertEqual(receipt, {**review, "status":"acknowledged", "audit_id":receipt["audit_id"]})
        self.assertEqual(self.client.post(path, json=review).status_code, 409)
        self.assertEqual(self.client.get(path, params=params).json(), [])
        self.assertEqual(self.incidents()[0]["status"], "acknowledged")
        self.assertIn("disk_pressure", self.client.get(self.url).json()["unresolved"])
        with self.sessions() as db:
            event = db.scalars(select(Audit).where(Audit.action=="incident.acknowledge")).one()
            self.assertEqual(str(event.id), receipt["audit_id"])
            self.assertEqual(str(event.reference), review["incident_id"])
            self.assertEqual(str(event.server_id), review["server_id"])
            self.assertEqual(event.actor, self.user)

    def test_status_reconciles_without_retry_or_actor_disclosure(self):
        self.collect(applications={"imail": "degraded"})
        path = self.prefix.removesuffix("/servers") + "/incident-review"
        review, = self.client.get(path, params={"hostname": self.payload["hostname"]}).json()
        link = self.url + "/incidents/" + review["incident_id"] + "/status"
        reader = {"Authorization": "Bearer reader"}
        expected = {k: review[k] for k in ("tenant_id", "server_id", "incident_id", "code", "hostname")}

        def check(state, revision):
            response = self.client.get(link, headers=reader)
            self.assertEqual(response.status_code, 200, response.text)
            self.assertIn("no-store", response.headers["cache-control"])
            self.assertEqual(response.json(), dict(expected, status=state, revision=revision))

        check("open", 1)
        self.assertEqual(self.client.get(link, headers={"Authorization":"Bearer other"}).status_code, 403)
        self.assertEqual(self.client.get(link.replace(str(self.tenant), str(self.other)),
            headers={"Authorization":"Bearer other"}).status_code, 404)
        for name in ("server_id", "incident_id"):
            self.assertEqual(self.client.get(link.replace(review[name], str(uuid4()))).status_code, 404)
        self.assertEqual(self.client.post(path, json=review).status_code, 200)
        check("acknowledged", 2)
        check("acknowledged", 2)
        self.collect(observed_at=now(), applications={"imail": "down"})
        check("open", 3)
        self.collect(observed_at=now(), applications={"imail": "ok"})
        check("resolved", 4)
        # The same alert code can recur. The original must remain resolved.
        self.collect(observed_at=now(), applications={"imail": "down"})
        check("resolved", 4)
        with self.sessions.begin() as db:
            events = db.scalars(select(Audit).where(Audit.reference == UUID(review["incident_id"]))).all()
            self.assertEqual(len(events), 4)
            db.delete(next(row for row in events if row.action == "incident.resolve"))
        self.assertEqual(self.client.get(link).status_code, 409)

    def test_status_rejects_missing_or_duplicated_acknowledgement(self):
        self.collect(disks=[99])
        incident = self.incidents()[0]["id"]
        link = self.url + "/incidents/" + incident
        self.assertEqual(self.client.post(link + "/acknowledge").status_code, 200)
        with self.sessions.begin() as db:
            ack = db.scalars(select(Audit).filter_by(action="incident.acknowledge")).one()
            db.add(Audit(server_id=ack.server_id, actor=self.user,
                         action=ack.action, reference=ack.reference))
        self.assertEqual(self.client.get(link + "/status").status_code, 409)
        with self.sessions.begin() as db:
            for row in db.scalars(select(Audit).filter_by(action="incident.acknowledge")):
                db.delete(row)
        self.assertEqual(self.client.get(link + "/status").status_code, 409)

    def test_review_expires_after_legacy_acknowledgement_or_resolution(self):
        path = self.prefix.removesuffix("/servers") + "/incident-review"
        params = {"hostname": self.payload["hostname"]}
        self.collect(disks=[99])
        review, = self.client.get(path, params=params).json()
        legacy = self.url + "/incidents/" + review["incident_id"] + "/acknowledge"
        self.assertEqual(self.client.post(legacy).status_code, 200)
        self.assertEqual(self.client.post(path, json=review).status_code, 409)
        self.assertEqual(self.collect(disks=[10], observed_at=now()).status_code, 200)
        self.assertEqual(self.incidents()[0]["status"], "resolved")
        self.assertEqual(self.client.post(path, json=review).status_code, 409)

    def test_failed_audit_and_escalation_require_fresh_review(self):
        from sqlalchemy import event
        from sqlalchemy.exc import SQLAlchemyError

        def unavailable(*args):
            raise SQLAlchemyError("synthetic audit failure")

        path = self.prefix.removesuffix("/servers") + "/incident-review"
        params = {"hostname": self.payload["hostname"]}
        self.collect(applications={"imail": "degraded"})
        first, = self.client.get(path, params=params).json()
        event.listen(Audit, "before_insert", unavailable)
        try:
            response = self.client.post(path, json=first)
            self.assertEqual(response.status_code, 503)
            self.assertNotIn("synthetic audit failure", response.text)
        finally:
            event.remove(Audit, "before_insert", unavailable)
        self.assertEqual(self.client.get(path, params=params).json(), [first])
        self.assertEqual(self.client.post(path, json=first).status_code, 200)
        self.collect(observed_at=now(), applications={"imail": "down"})
        current, = self.client.get(path, params=params).json()
        self.assertEqual(current["incident_id"], first["incident_id"])
        self.assertEqual(current["severity"], "critical")
        self.assertEqual(current["revision"], first["revision"] + 2)
        self.assertEqual(self.client.post(path, json=first).status_code, 409)
        self.assertEqual(self.client.post(path, json=current).status_code, 200)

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

    def test_disabled_registration_and_exact_actor_receipt(self):
        path = self.prefix.removesuffix("/servers") + "/inventory-registration"
        foreign = path.replace(str(self.tenant), str(self.other))
        payload = dict(request_id=str(uuid4()), name="Synthetic inventory",
                       hostname="inventory.example.invalid", region="lesotho",
                       role="storage")
        params = {"request_id": payload["request_id"]}
        missing = self.client.get(path, params=params)
        self.assertEqual(missing.status_code, 404)
        self.assertIn("no-store", missing.headers["cache-control"])
        for change in ({"name": "  "}, {"name": " leading"}, {"name": "bad\nname"},
                       {"hostname": "Inventory.Example.Invalid"},
                       {"hostname": "https://example.invalid"},
                       {"hostname": "127.0.0.1"}, {"hostname": "bad_.invalid"},
                       {"hostname": "bad-.invalid"}, {"hostname": "host..invalid"},
                       {"region": "Upper"}, {"region": "two words"}, {"role": "other"},
                       {"request_id": str(UUID(int=0))}, {"status": "active"},
                       {"public_ip": "192.0.2.1"}, {"provider": "not permitted"},
                       {"tenant_id": str(self.other)}, {"notes": "not permitted"}):
            response = self.client.post(path, json={**payload, **change})
            self.assertEqual(response.status_code, 422, change)
        for token in ("reader", "other"):
            headers = {"Authorization": "Bearer " + token}
            self.assertEqual(self.client.post(path, json=payload, headers=headers).status_code, 403)
        response = self.client.post(path, json=payload)
        self.assertEqual(response.status_code, 200, response.text)
        receipt = response.json()
        self.assertEqual(receipt, dict(payload, tenant_id=str(self.tenant),
                                     status="disabled", server_id=payload["request_id"],
                                     audit_id=receipt["audit_id"]))
        self.assertEqual(UUID(receipt["audit_id"]).version, 4)
        self.assertIn("no-store", response.headers["cache-control"])
        for change in ({}, {"name": "Different"}, {"request_id": str(uuid4())}):
            self.assertEqual(self.client.post(path, json={**payload, **change}).status_code, 409)
        for token in ("reader", "other", "peer"):
            headers = {"Authorization": "Bearer " + token}
            self.assertEqual(self.client.get(path, params=params, headers=headers).status_code,
                             404 if token == "peer" else 403)
        self.assertEqual(self.client.get(foreign, params=params,
            headers={"Authorization": "Bearer other"}).status_code, 404)
        self.assertEqual(self.client.post(foreign, json=payload,
            headers={"Authorization": "Bearer other"}).status_code, 409)
        self.assertEqual(self.client.get(path, params=params).json(), receipt)
        self.assertEqual(self.client.get(path, params=params).json(), receipt)
        with self.sessions() as db:
            row = db.get(Server, UUID(payload["request_id"]))
            self.assertEqual((row.tenant_id, row.status, row.roles_json),
                             (self.tenant, "disabled", '["storage"]'))
            self.assertIsNone(row.public_ip)
            self.assertIsNone(row.provider)
            self.assertIsNone(row.notes)
            event = db.scalars(select(Audit).where(Audit.server_id == row.id)).one()
            self.assertEqual((event.actor, event.reference, event.action),
                             (self.user, row.id, "server.register.reviewed"))
            for model in (Sample, Incident, Review):
                self.assertEqual(list(db.scalars(select(model).where(model.server_id == row.id))), [])
        foreign_payload = {**payload, "request_id": str(uuid4())}
        foreign_receipt = self.client.post(foreign, json=foreign_payload,
            headers={"Authorization": "Bearer other"})
        self.assertEqual(foreign_receipt.status_code, 200)
        self.assertEqual(foreign_receipt.json()["tenant_id"], str(self.other))
        self.assertEqual(self.client.get(path, params=params).json(), receipt)
        self.assertEqual(self.client.get(path, params={"request_id": self.url.split("/")[-1]}).status_code, 404)
        # A change followed by a reversal still invalidates attestation.
        url = self.prefix + "/" + payload["request_id"]
        self.assertEqual(self.client.patch(url, json={"name": "Changed"}).status_code, 200)
        self.assertEqual(self.client.patch(url, json={"name": payload["name"]}).status_code, 200)
        self.assertEqual(self.client.get(path, params=params).status_code, 409)

    def test_disabled_registration_rolls_back_failed_audit(self):
        from sqlalchemy import event
        from sqlalchemy.exc import SQLAlchemyError

        def unavailable(*args):
            raise SQLAlchemyError("synthetic audit failure")

        path = self.prefix.removesuffix("/servers") + "/inventory-registration"
        payload = dict(request_id=str(uuid4()), name="Rollback fixture",
                       hostname="rollback.example.invalid", region="lesotho",
                       role="backup")
        event.listen(Audit, "before_insert", unavailable)
        try:
            failed = self.client.post(path, json=payload)
            self.assertEqual(failed.status_code, 503)
            self.assertIn("no-store", failed.headers["cache-control"])
            self.assertNotIn("synthetic audit failure", failed.text)
        finally:
            event.remove(Audit, "before_insert", unavailable)
        self.assertEqual(self.client.get(path, params={"request_id": payload["request_id"]}).status_code, 404)
        with self.sessions() as db:
            self.assertIsNone(db.get(Server, UUID(payload["request_id"])))
            self.assertEqual(list(db.scalars(select(Audit).where(Audit.reference == UUID(payload["request_id"])))), [])
        response = self.client.post(path, json=payload)
        self.assertEqual(response.status_code, 200)
        with self.sessions.begin() as db:
            db.add(Audit(server_id=UUID(payload["request_id"]), actor=self.user,
                         action="server.register.reviewed", reference=UUID(payload["request_id"])))
        self.assertEqual(self.client.get(path, params={"request_id": payload["request_id"]}).status_code, 409)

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
