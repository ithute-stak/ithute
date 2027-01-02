"""Restore disposable local identities independently of the service database.

No external identity, real credentials, raw user records or exported secret
provider. Archives exist only in rehearse.disposable()'s private temporary
directory; all session/flow/device records are retired before capture.
"""
from contextlib import contextmanager
from dataclasses import dataclass, field, replace
from secrets import token_hex, token_urlsafe
from unittest.mock import patch

from fastapi import FastAPI
from fastapi.testclient import TestClient
from httpx import Client
from sqlalchemy import create_engine, text
from .fixture_login import configured_fixture_login
from ithute_shared.login import initialize
from ithute_shared.security import ProductSecurity, initialize as controls
from .composite_login_delta import validate_inventory, reconcile_retired
from .composite_native_sessions import NativeRestoredSessions, require_loopback_origin
from .rehearse import snapshot
from .workload_archive import validate_partial_snapshot

FIXTURES = {"billing": ("catalog", "catalog_restored", "catalog_other_auth"),
            "hardware": ("hardware_registration", "hardware_registration_restore",
                         "hardware_registration_cross"),
            "hosting": ("project_status", "project_status_restore", "project_status_cross"),
            "domains": ("cert", "cert_restore", "cert_cross_auth"),
            "customer_operations": ("customer_claim", "customer_claim_restore", "customer_claim_cross"),
            "developer": ("developer_stage", "developer_stage_restore", "developer_stage_cross"),
            "operations": ("operations_archive", "operations_archive_restore", "operations_archive_cross"),
            "business_documents": ("documents_archive", "documents_archive_restore", "documents_archive_cross")}
REFERENCE = "disposable-composite-factor"
INITIAL = 1_800_000_000
RECOVERED = INITIAL + 30


@dataclass(repr=False)
class Actor:
    tenant: str
    subject: str
    username: str
    rights: frozenset
    password: str = field(repr=False)
    token: str = field(default="", repr=False)


@contextmanager
def restricted_login(engine, *, secured, forbidden):
    # These names are from FIXTURES and a fresh private cluster, not CLI input.
    role, secret = "composite_fixture_login", token_hex(32)
    with engine.begin() as db:
        for name in forbidden:
            db.exec_driver_sql(f"REVOKE CONNECT ON DATABASE {name} FROM PUBLIC")
        db.exec_driver_sql(f"REVOKE CONNECT ON DATABASE {engine.url.database} FROM PUBLIC")
        db.exec_driver_sql(f"CREATE ROLE {role} LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT PASSWORD '{secret}'")
        db.exec_driver_sql(f"GRANT CONNECT ON DATABASE {engine.url.database} TO {role}")
        grants = [
            "GRANT USAGE ON SCHEMA product_login TO {role}",
            "GRANT SELECT ON ALL TABLES IN SCHEMA product_login TO {role}",
            "GRANT UPDATE (failures, retry) ON product_login.accounts TO {role}",
            "GRANT INSERT, DELETE ON product_login.sessions TO {role}",
            "GRANT UPDATE (expires) ON product_login.sessions TO {role}",
        ]
        if secured:
            grants.extend([
                "GRANT INSERT ON product_login.security_events TO {role}",
                "GRANT USAGE ON SEQUENCE product_login.security_events_id_seq TO {role}",
                "GRANT INSERT, DELETE ON product_login.security_devices TO {role}",
                "GRANT UPDATE (last_step, failures, retry) ON product_login.security_factors TO {role}",
            ])
        for statement in grants:
            db.exec_driver_sql(statement.format(role=role))
    runtime = create_engine(engine.url.set(username=role, password=secret), hide_parameters=True)
    try:
        with runtime.connect() as db:
            assert not db.scalar(text("SELECT rolsuper OR rolcreaterole OR rolcreatedb FROM pg_roles WHERE rolname=current_user"))
            assert not db.scalar(text("SELECT has_schema_privilege(current_user,'product_login','CREATE')"))
            for name in forbidden:
                assert not db.scalar(text("SELECT has_database_privilege(current_user,:name,'CONNECT')"), {"name": name})
            for name in ("tenant", "subject", "permissions", "digest", "salt", "active"):
                assert not db.scalar(text("SELECT has_column_privilege(current_user,'product_login.accounts',:name,'UPDATE')"), {"name": name})
            for name in ("deployment", "accounts", "flows") + (("security_requests", "security_members", "security_events") if secured else ()):
                for operation in ("UPDATE", "DELETE", "TRUNCATE"):
                    # Column-specific account counter access is allowed, not table UPDATE.
                    assert not db.scalar(text("SELECT has_table_privilege(current_user,:name,:op)"),
                                         {"name": "product_login."+name, "op": operation})
        yield runtime
    finally:
        runtime.dispose()


class CompositeFixtureLogin:
    def __init__(self, product, engine, *, secured):
        self.product, self.source, self.secured = product, engine, secured
        self.prefix, self.service_restore, self.cross = FIXTURES[product]
        assert engine.url.database == self.prefix+"_auth" and engine.url.host == "127.0.0.1"
        self.actors, self.factors = [], {}
        self.policy_right = {"billing": "billing.manage", "hardware": "hardware.collect",
            "hosting": "hosting.manage", "domains": "domains.review",
            "customer_operations": "customer_operations.review",
            "developer": "developer.clients", "operations": "operations.manage",
            "business_documents": "business_documents.review"}[product]
        self.roles = {"fixture-reviewer": [self.policy_right]}
        initialize(engine, product)
        if secured:
            controls(engine, product)
        self.login = self._login(engine)
        self.restored = self.baseline = None
        self.expected_events = []
        self.native_origin = None
        self.secondary_native = None
        self.secondary_retired = False

    def _login(self, engine):
        security = ProductSecurity(self.product, engine, roles=self.roles,
            secret=lambda tenant, actor, reference: self.factors.get((tenant, actor, reference))) if self.secured else None
        return configured_fixture_login(self.product, engine, security=security)

    def _code(self, actor, instant):
        if not self.secured:
            return None
        import pyotp
        return pyotp.TOTP(self.factors[actor.tenant, actor.subject, REFERENCE]).at(instant)

    def _local(self, actor, instant, code):
        with patch("ithute_shared.security.time", return_value=instant):
            return self.login.local(actor.tenant, actor.username, actor.password, code=code)

    def _event(self, actor, action):
        if self.secured:
            self.expected_events.append((actor.tenant, actor.subject, action))

    def _sign_in(self, actor, instant, *, restored=False):
        if self.secured:
            assert self.login.security.enrolled(actor.tenant, actor.subject)
            assert self._local(actor, instant, None) is None
        code = self._code(actor, instant)
        result = self._local(actor, instant, code)
        assert result is not None
        token = result["token"]
        grant = self.login.resolve(token)
        assert grant and (grant.product, grant.tenant, grant.subject, grant.permissions) == (
            self.product, actor.tenant, actor.subject, actor.rights)
        if restored:
            self._event(actor, "login.password")
        if self.secured:
            assert self._local(actor, instant, code) is None
            assert self.login.resolve(token) == grant
            if restored:
                self._event(actor, "factor.failed")
        return token

    def provision_and_sign_in(self, tenant, subject, username, permissions):
        actor = Actor(str(tenant), str(subject), username, frozenset(permissions), token_urlsafe(24))
        direct = actor.rights
        if self.secured and username == "reviewer":
            assert self.policy_right in direct
            direct = direct - {self.policy_right}
        self.login.provision(actor.tenant, actor.subject, username, sorted(direct), password=actor.password)
        if self.secured:
            import pyotp
            self.factors[actor.tenant, actor.subject, REFERENCE] = pyotp.random_base32()
            self.login.security.enroll(actor.tenant, actor.subject, REFERENCE)
            if username == "reviewer":
                # Create actual historical local role decisions through the
                # shared product security routes using independent synthetic
                # authenticated actors; no operator or external provider.
                maker = next(a for a in self.actors if a.tenant == actor.tenant and a.username == "policy-maker")
                approver = next(a for a in self.actors if a.tenant == actor.tenant and a.username == "policy-approver")
                assert len({maker.subject, approver.subject, actor.subject}) == 3
                app = FastAPI()
                self.login.install(app, self.product)
                path = f"/api/v1/{self.product}/tenants/{actor.tenant}/security/requests"
                def headers(a):
                    return {"Authorization": "Bearer "+a.token}
                with TestClient(app) as client:
                    response = client.post(path, json={"subject": actor.subject, "role": "fixture-reviewer"},
                        headers=headers(maker))
                    assert response.status_code == 201
                    decision = path+"/"+response.json()["id"]+"/decision"
                    denied = client.post(decision, json={"approve": True}, headers=headers(maker))
                    assert denied.status_code == 403
                    accepted = client.post(decision, json={"approve": True}, headers=headers(approver))
                    assert accepted.status_code == 200 and accepted.json() == {"status": "approved"}
        actor.token = self._sign_in(actor, INITIAL)
        self.actors.append(actor)
        return actor.token

    def recover(self, fresh, pg, stack, *, service_partial):
        ordinary = 6 if self.product in ("customer_operations", "developer") else 5
        assert len(self.actors) == ordinary + (4 if self.secured else 0)
        assert service_partial == self.prefix+"_partial"
        prior_tokens = [actor.token for actor in self.actors]
        for token in prior_tokens:
            self.login.logout(token)
            assert self.login.resolve(token) is None
        self.baseline = snapshot(self.source)
        validate_inventory(self.baseline, self.product, secured=self.secured, actors=len(self.actors), reviewers=2)
        source_name = self.prefix+"_auth"
        restore_name, partial_name = source_name+"_restore", source_name+"_partial"
        self.restored, partial = fresh(restore_name), fresh(partial_name)
        for engine in (self.restored, partial):
            stack.callback(engine.dispose)
            assert engine.url.host == self.source.url.host == "127.0.0.1"
            assert engine.url.port == self.source.url.port
        # Omit precisely the actor inventory (all transient dependent sessions
        # are empty). The known-incomplete archive must never serve a login.
        pg("pg_dump", "-Fc", "--schema=product_login", "--exclude-table-data=product_login.accounts",
           "-f", "incomplete-auth.dump", source_name)
        pg("pg_restore", "-e", "-1", "-d", partial_name, "incomplete-auth.dump")
        validate_partial_snapshot(self.baseline, snapshot(partial), ("product_login", "accounts"))
        pg("pg_dump", "-Fc", "--schema=product_login", "-f", "complete-auth.dump", source_name)
        pg("pg_restore", "-e", "-1", "-d", restore_name, "complete-auth.dump")
        assert snapshot(self.restored) == self.baseline and snapshot(self.source) == self.baseline
        if self.secured:
            def counter(engine):
                with engine.connect() as db:
                    return tuple(db.execute(text("SELECT last_value,is_called FROM product_login.security_events_id_seq")).one())
            assert counter(self.restored) == counter(self.source)
        forbidden = (source_name, partial_name, self.prefix+"_source", self.service_restore,
                     service_partial, self.cross)
        runtime = stack.enter_context(restricted_login(self.restored, secured=self.secured, forbidden=forbidden))
        self.login = self._login(runtime)
        assert all(self.login.resolve(t) is None for t in prior_tokens)
        for actor in self.actors:
            if self.secured:
                assert self._local(actor, INITIAL, self._code(actor, INITIAL)) is None
                self._event(actor, "factor.failed")
                if actor.username == "writer":
                    code = self._code(actor, RECOVERED)
                    key = (actor.tenant, actor.subject, REFERENCE)
                    seed = self.factors.pop(key)
                    try:
                        assert self._local(actor, RECOVERED, code) is None
                        self._event(actor, "factor.failed")
                    finally:
                        self.factors[key] = seed
            actor.token = self._sign_in(actor, RECOVERED, restored=True)
        assert not set(prior_tokens) & {actor.token for actor in self.actors}
        assert snapshot(self.source) == self.baseline
        return self.login, dict(zip(prior_tokens, (a.token for a in self.actors), strict=True)), (restore_name, partial_name)

    def rotate_native(self, origin):
        """Retire the recovery tokens and issue actual native HTTP sessions.

        Keep the established independent full-restore checks; this added
        installed workload mode then checks every actor using the real
        product auth/session routes over the restored restricted authority.
        """
        assert self.restored is not None and self.baseline is not None
        assert self.native_origin is None
        require_loopback_origin(origin)
        instant = RECOVERED + 30
        prior = [actor.token for actor in self.actors]
        with Client(base_url=origin, trust_env=False, timeout=10, follow_redirects=False) as client:
            sessions = NativeRestoredSessions(self.product, client, self.login.resolve, self._event)
            # Login admission remains bounded by performing native sign-ins
            # serially. Concurrent authenticated workload requests are not
            # serialized. The synthetic security clock is scoped to these
            # requests only, not to the timed load or session expiry.
            for actor in self.actors:
                sessions.logout(actor)
                with patch("ithute_shared.security.time", return_value=instant):
                    sessions.sign_in(actor, code=self._code(actor, instant))
            assert not set(prior) & {actor.token for actor in self.actors}
            assert all(self.login.resolve(token) is None for token in prior)
            assert snapshot(self.source) == self.baseline
        self.native_origin = origin
        return dict(zip(prior, (a.token for a in self.actors), strict=True))

    def secondary_sessions(self):
        """Open a distinct native session for every actor at the next factor step.

        Used by the encrypted document workload for genuine same-owner
        read/write contention. All actors advance their factors uniformly, so
        the existing exact per-actor reconciliation remains applicable.
        """
        assert self.native_origin is not None and self.secondary_native is None
        self.secondary_native = [replace(actor) for actor in self.actors]
        instant = RECOVERED + 60
        primary = [actor.token for actor in self.actors]
        with Client(base_url=self.native_origin, trust_env=False, timeout=10,
                    follow_redirects=False) as client:
            sessions = NativeRestoredSessions(self.product, client, self.login.resolve, self._event)
            for actor in self.secondary_native:
                with patch("ithute_shared.security.time", return_value=instant):
                    sessions.sign_in(actor, code=self._code(actor, instant))
        secondary = [actor.token for actor in self.secondary_native]
        assert len(set(primary + secondary)) == 2 * len(primary)
        assert all(self.login.resolve(t) is not None for t in primary + secondary)
        return dict(zip(primary, secondary, strict=True))

    def retire_secondary_sessions(self):
        """Verify independent sign-out while every primary session survives."""
        assert self.secondary_native is not None and not self.secondary_retired
        with Client(base_url=self.native_origin, trust_env=False, timeout=10,
                    follow_redirects=False) as client:
            sessions = NativeRestoredSessions(self.product, client, self.login.resolve, self._event)
            for actor in self.secondary_native:
                sessions.logout(actor)
        assert all(self.login.resolve(actor.token) is not None for actor in self.actors)
        self.secondary_retired = True

    def retire(self):
        assert self.restored is not None and self.baseline is not None
        if self.secondary_native is not None and not self.secondary_retired:
            self.retire_secondary_sessions()
        if self.native_origin is None:
            for actor in self.actors:
                self.login.logout(actor.token)
                assert self.login.resolve(actor.token) is None
                self._event(actor, "session.logout")
        else:
            with Client(base_url=self.native_origin, trust_env=False, timeout=10,
                        follow_redirects=False) as client:
                sessions = NativeRestoredSessions(self.product, client, self.login.resolve, self._event)
                for actor in self.actors:
                    sessions.logout(actor)
        current = snapshot(self.restored)
        assert snapshot(self.source) == self.baseline
        return reconcile_retired(self.baseline, current, product=self.product, secured=self.secured,
            actors=len(self.actors), reviewers=2, last_step=(RECOVERED//30 + int(self.native_origin is not None) +
                                             int(self.secondary_native is not None)) if self.secured else None,
            expected_events=self.expected_events)
