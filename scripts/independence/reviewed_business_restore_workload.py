"""Customer support claims and disabled Developer registrations under restored load.

The only databases are freshly created by disposable(). Every account, approval,
ticket, message and receipt is synthetic. No credential creation, user
communications, payment, webhook delivery or external provider is invoked.
"""
import argparse
from contextlib import ExitStack
from datetime import datetime, timezone, timedelta
import json
from hashlib import sha256
from secrets import token_urlsafe
from threading import Event
from time import perf_counter, time
from uuid import UUID, uuid4

from httpx import Client
from sqlalchemy import text
from sqlalchemy.orm import sessionmaker

from ithute_shared.licensing import ProductLicenses, Subscription
from ithute_shared.login import ProductLogin, initialize as initialize_login
from .measure_tenant_sessions import _loopback
from .rehearse import disposable, snapshot
from .reviewed_business_delta import claim_receipt, reconcile_claims, stage_event
from .reviewed_workload import ROUNDS, evidence, measure_batches, reader_indices
from .workload_archive import rehearse_partial
from .composite_fixture_login import CompositeFixtureLogin

SIZE = 512
STAMP = datetime(2026, 1, 1, tzinfo=timezone.utc)
CUSTOMER = "customer_operations"
DEVELOPER = "developer"


def no_provider(*args, **kwargs):
    raise AssertionError("Unexpected provider or external action")


def checked(response, status=200):
    assert response.status_code == status, (response.request.method,
                                            response.request.url.path, response.status_code)
    if status == 200:
        assert "no-store" in response.headers["cache-control"]
    return response.json()


def customer_seed(source, tenants, writers, readers, owners):
    from ithute_customer_operations import storage as m

    m.initialize(source)
    tickets, audits, messages, notifications = [], [], [], []
    intents, old = [[], []], [[], []]
    for lane, tenant in enumerate(tenants):
        for i in range(SIZE):
            key, instant = uuid4(), STAMP + timedelta(seconds=i)
            number = f"MD-20260101-{lane * SIZE + i:08X}"
            priority = "urgent" if i % 2 else "normal"
            assigned = ROUNDS <= i < SIZE - 1
            review = dict(tenant_id=str(tenant), ticket_id=str(key), ticket_number=number,
                          staff_id=str(readers[lane] if assigned else writers[lane]),
                          priority=priority, revision=2, messages=2)
            intents[lane].append(review)
            tickets.append(dict(id=key, tenant_id=tenant, ticket_number=number,
                created_by_user_id=owners[lane], assigned_to_user_id=readers[lane] if assigned else None,
                subject=f"Synthetic support {lane}-{i}", category="support",
                description="Disposable independent workflow load fixture",
                status=m.SupportTicketStatus.open, priority=m.SupportTicketPriority(priority),
                created_at=instant, updated_at=instant+timedelta(seconds=1+int(assigned)), closed_at=None))
            audits.append(dict(id=uuid4(), tenant_id=tenant, actor_user_id=owners[lane],
                action="support.ticket.create", resource_type="support_ticket",
                resource_id=str(key), created_at=instant))
            audits.append(dict(id=uuid4(), tenant_id=tenant, actor_user_id=readers[lane],
                action="support.note.create", resource_type="support_ticket",
                resource_id=str(key), created_at=instant+timedelta(seconds=1)))
            notifications.append(dict(id=uuid4(), tenant_id=tenant, user_id=owners[lane],
                category="support", severity="info", title=f"Support ticket {number} opened",
                message=f"Synthetic support {lane}-{i}", action_url="/support", created_at=instant))
            for private in (False, True):
                messages.append(dict(id=uuid4(), ticket_id=key,
                    author_user_id=readers[lane] if private else owners[lane],
                    author_role="platform" if private else "customer",
                    body=f"Synthetic {'internal' if private else 'public'} {lane}-{i}",
                    is_internal=private, created_at=instant))
            if assigned:
                receipt = claim_receipt(review)
                old[lane].append(receipt)
                audits.append(dict(id=UUID(receipt["audit_id"]), tenant_id=tenant,
                    actor_user_id=readers[lane], action="support.ticket.claim",
                    resource_type="support_ticket", resource_id=str(key),
                    created_at=instant+timedelta(seconds=2)))
    with source.begin() as db:
        db.execute(m.Account.__table__.insert(), [{"tenant_id": key} for key in tenants])
        db.execute(m.SupportTicket.__table__.insert(), tickets)
        db.execute(m.SupportTicketMessage.__table__.insert(), messages)
        db.execute(m.Notification.__table__.insert(), notifications)
        db.execute(m.AuditLog.__table__.insert(), audits)
        ancillary = []
        for lane, tenant in enumerate(tenants):
            ticket = UUID(intents[lane][-2]["ticket_id"])
            profile = dict(billing_email=f"fixture-{lane}@example.invalid", phone=None,
                           address_line1=f"Fixture premises {lane}", address_line2=None,
                           city="Fixture", country="Lesotho", company_registration_number=f"SYN-{lane}",
                           tax_number=None)
            db.execute(m.CustomerProfile.__table__.insert(), dict(
                id=uuid4(), tenant_id=tenant, created_at=STAMP, updated_at=STAMP, **profile))
            db.execute(m.Application.__table__.insert(), dict(tenant_id=tenant,
                applicant=owners[lane], company_name=f"Fixture company {lane}", plan_code="fixture-trial",
                status="approved", reviewer=readers[lane], reason=None, created_at=STAMP,
                decided_at=STAMP+timedelta(seconds=1)))
            db.execute(m.TrialRequest.__table__.insert(), dict(tenant_id=tenant, plan_code="fixture-trial",
                period_days=14+lane, created_at=STAMP+timedelta(seconds=1)))
            for action, actor in (("customer.application.create", owners[lane]),
                                  ("customer.application.approved", readers[lane])):
                db.execute(m.AuditLog.__table__.insert(), dict(id=uuid4(), tenant_id=tenant,
                    actor_user_id=actor, action=action, resource_type="application",
                    resource_id=str(tenant), created_at=STAMP+timedelta(seconds=1)))
            incident, reference, notice = uuid4(), uuid4(), uuid4()
            db.execute(m.ServiceIncident.__table__.insert(), dict(id=incident, tenant_id=tenant,
                title=f"Fixture resolved incident {lane}", summary="Synthetic local historical status",
                status=m.ServiceIncidentStatus.resolved, impact=m.ServiceIncidentImpact.major,
                started_at=STAMP, resolved_at=STAMP+timedelta(minutes=1),
                created_by_user_id=readers[lane], created_at=STAMP, updated_at=STAMP+timedelta(minutes=1)))
            db.execute(m.TicketContext.__table__.insert(), dict(ticket_id=ticket, product="hosting",
                reference=reference, linked_by=readers[lane]))
            db.execute(m.Notification.__table__.insert(), dict(id=notice, tenant_id=tenant,
                user_id=owners[lane], category="support", severity="info",
                title=f"Fixture read notice {lane}", message="Synthetic retained notice",
                action_url="/support", created_at=STAMP+timedelta(days=1),
                read_at=STAMP+timedelta(days=1, seconds=1)))
            ancillary.append(dict(profile=profile, incident=str(incident), ticket=str(ticket),
                reference=str(reference), notice=str(notice)))
    return intents, old, ancillary


def developer_seed(source, tenants, readers, owner_ids, approvers):
    from ithute_developer import storage as m

    m.initialize(source)
    requests, clients, audits = [], [], []
    intents, old = [[], []], [[], []]
    for lane, tenant in enumerate(tenants):
        for i in range(SIZE):
            key, instant = uuid4(), STAMP+timedelta(seconds=i)
            owner = owner_ids[lane][i]
            requested = dict(request_id=str(key), tenant_id=str(tenant),
                owner_user_id=str(owner), requested_product="email",
                client_id=f"fixture.{lane}.{i}", name=f"Synthetic disabled client {lane}-{i}",
                scopes=["mail.read"])
            intents[lane].append(requested)
            requests.append(dict(id=key, tenant_id=tenant, owner_user_id=owner,
                product="email", justification="Synthetic independent reviewed access request",
                status="approved", reviewer=approvers[lane], created_at=instant,
                decided_at=instant+timedelta(seconds=1)))
            for action, actor in (("access.request", owner), ("access.approved", approvers[lane])):
                audits.append(dict(id=uuid4(), tenant_id=tenant, actor_user_id=actor,
                    action=action, resource_type="access_requests", resource_id=str(key),
                    created_at=instant))
            if i >= ROUNDS:
                client = uuid4()
                clients.append(dict(id=client, tenant_id=tenant, owner_user_id=owner,
                    product="email", client_id=requested["client_id"], name=requested["name"],
                    scopes=requested["scopes"], active=False, created_at=instant+timedelta(seconds=2)))
                audits.append(dict(id=uuid4(), tenant_id=tenant, actor_user_id=readers[lane],
                    resource_type="clients", resource_id=str(client), action=stage_event(requested),
                    created_at=instant+timedelta(seconds=2)))
                old[lane].append({**requested, "id": str(client), "active": False,
                                  "credential_issued": False})
    with source.begin() as db:
        db.execute(m.Account.__table__.insert(), [{"tenant_id": key} for key in tenants])
        db.execute(m.Request.__table__.insert(), requests)
        db.execute(m.Client.__table__.insert(), clients)
        db.execute(m.AuditLog.__table__.insert(), audits)
        ancillary = []
        for lane, tenant in enumerate(tenants):
            # The prior credential is only an irreversible synthetic digest,
            # already revoked. No usable credential exists or is exported.
            owner, client, key, hook, reference = owner_ids[lane][0], uuid4(), uuid4(), uuid4(), uuid4()
            db.execute(m.Client.__table__.insert(), dict(id=client, tenant_id=tenant,
                owner_user_id=owner, product="email", client_id=f"fixture.retired.{lane}",
                name=f"Fixture retired client {lane}", scopes=["events:mail.received"], active=False,
                created_at=STAMP))
            db.execute(m.ApiKey.__table__.insert(), dict(id=key, tenant_id=tenant, owner_user_id=owner,
                product="email", name=f"Fixture revoked key {lane}", prefix=f"fixture-{lane}",
                key_hash=sha256(("synthetic never-issued digest "+str(key)).encode()).hexdigest(),
                scopes=json.dumps(["mail.read"]), created_at=STAMP,
                expires_at=STAMP+timedelta(days=1), revoked_at=STAMP+timedelta(seconds=1)))
            db.execute(m.Subscription.__table__.insert(), dict(id=hook, tenant_id=tenant,
                owner_user_id=owner, product="email", client=client, event="mail.received",
                target=f"https://fixture-{lane}.invalid/never-dispatch", reference_id=reference,
                active=False, created_at=STAMP))
            for action, kind, resource in (("client.register", "clients", client),
                    ("client.disable", "clients", client), ("api_key.create", "api_key", key),
                    ("api_key.revoke", "api_key", key), ("webhook.register", "webhooks", hook)):
                db.execute(m.AuditLog.__table__.insert(), dict(id=uuid4(), tenant_id=tenant,
                    actor_user_id=owner, action=action, resource_type=kind, resource_id=str(resource),
                    created_at=STAMP+timedelta(seconds=1)))
            ancillary.append(dict(client=str(client), key=str(key), hook=str(hook), reference=str(reference)))
    return intents, old, ancillary


def history(product, root, clients, ancillary, tenants, owners, readers, lane):
    """Compare real read-only receipts using exact known synthetic ownership."""
    operator, reviewer, owner = clients[lane*3:lane*3+3]
    item = ancillary[lane]
    if product == CUSTOMER:
        profile = checked(owner.get(root+"/profile"))
        assert profile == dict(tenant_id=str(tenants[lane]), **item["profile"])
        decision = checked(reviewer.get(root+"/application/review/status"))
        assert decision["status"] == "approved" and decision["reviewed_by_me"] is True
        assert decision["applicant"] == str(owners[lane]) and decision["trial_days"] == 14+lane
        assert decision["tenant_id"] == str(tenants[lane]) and decision["plan_code"] == "fixture-trial"
        status = checked(owner.get(root+"/status"))
        assert status["status"] == "operational" and len(status["incidents"]) == 1
        assert status["incidents"][0]["id"] == item["incident"] and status["incidents"][0]["status"] == "resolved"
        context_route = root+"/tickets/"+item["ticket"]+"/context"
        context = checked(reviewer.get(context_route))
        assert context == dict(ticket_id=item["ticket"], product="hosting",
                    reference=item["reference"], linked_by=str(readers[lane]))
        checked(owner.get(context_route), 403)
        notices = checked(owner.get(root+"/notifications"))["items"]
        assert notices[0]["id"] == item["notice"] and notices[0]["read_at"] is not None
        assert item["notice"] not in {row["id"] for row in checked(operator.get(root+"/notifications"))["items"]}
        return profile, decision, status, context, notices
    keys = checked(owner.get(root+"/keys"))
    assert len(keys) == 1 and keys[0]["id"] == item["key"] and keys[0]["revoked"] is True
    assert keys[0]["key"] is None and "key_hash" not in keys[0]
    assert checked(operator.get(root+"/keys")) == []
    hooks = checked(owner.get(root+"/webhooks"))
    assert len(hooks) == 1 and hooks[0]["id"] == item["hook"] and hooks[0]["active"] is False
    assert hooks[0]["reference_id"] == item["reference"] and hooks[0]["client"] == item["client"]
    assert checked(operator.get(root+"/webhooks")) == []
    clients_list = checked(owner.get(root+"/clients"))
    retired = next(row for row in clients_list if row["id"] == item["client"])
    assert retired["active"] is False and retired["owner_user_id"] == str(owners[lane])
    # Use a canonical ordering, since the underlying read route does not sort.
    return keys, hooks, sorted(clients_list, key=lambda row: row["id"])


def product_app(product, login, runtime, tenants, eligible, writers, readers, down, calls,
                *, expired=False):
    if product == CUSTOMER:
        from ithute_customer_operations import create_app
        from ithute_customer_operations.service import Customers

        def staff(tenant, actor):
            calls.append((tenant, actor, down.is_set()))
            if down.is_set():
                raise OSError("Synthetic staff directory unavailable")
            return tenant in tenants and actor in (
                writers[tenants.index(tenant)], readers[tenants.index(tenant)])

        service = Customers(sessionmaker(runtime), no_provider, no_provider, staff)
        required = {"customer.read": "read", "platform.owner": "review"}
    else:
        from ithute_developer import create_app
        from ithute_developer.service import Developer, Entitlement

        def policy(tenant, owner, requested):
            calls.append((tenant, owner, down.is_set()))
            if down.is_set():
                raise OSError("Synthetic entitlement unavailable")
            if tenant in tenants and owner in eligible[tenants.index(tenant)] and requested == "email":
                return Entitlement(tenant, owner, requested, True, True,
                                   frozenset({"mail.read"}), 1)
            return None

        service = Developer(sessionmaker(runtime), policy, no_provider)
        required = {"developer.read": "read", "developer.clients": "stage"}
    instance = create_app(verify=login, service=service)
    ProductLicenses(product, {"fixture": {product: sorted(set(required.values()))}}, [
        Subscription(str(org), "fixture", "active", 0, 1 if expired else int(time())+1800)
        for org in tenants], required=required).install(instance)
    return instance


def auth_header(token):
    return {"Authorization": "Bearer " + token}


def exercise(product, *, secured, reverse, native_http_login=False):
    if product == CUSTOMER:
        from .customer_claim_browser import restricted
        prefix = "customer_claim"
        rights = ["customer.read", "platform.owner"]
        member_rights = ["customer.read"]
    else:
        from .developer_stage_browser import restricted
        prefix = "developer_stage"
        rights = ["platform.owner", "developer.step_up", "developer.clients", "developer.read"]
        member_rights = ["developer.read"]
    with disposable() as (fresh, pg), ExitStack() as stack:
        source, restored, auth, cross = [fresh(prefix+"_"+suffix) for suffix in
                                         ("source", "restore", "auth", "cross")]
        for engine in (source, restored, auth, cross):
            stack.callback(engine.dispose)
        tenants, writers, readers, owners, approvers = [[uuid4(), uuid4()] for _ in range(5)]
        fixture_login = CompositeFixtureLogin(product, auth, secured=secured)
        login = fixture_login.login
        tokens = []
        for lane, tenant in enumerate(tenants):
            if secured:
                fixture_login.provision_and_sign_in(tenant, uuid4(), "policy-maker", ["guard.request"])
                fixture_login.provision_and_sign_in(tenant, uuid4(), "policy-approver", ["guard.review"])
            reviewer_rights = sorted(set(rights) | ({fixture_login.policy_right} if secured else set()))
            for label, actor, permissions in (("writer", writers[lane], rights),
                    ("reviewer", readers[lane], reviewer_rights), ("owner", owners[lane], member_rights)):
                tokens.append(fixture_login.provision_and_sign_in(tenant, actor, label, permissions))
        initialize_login(cross, "identity")
        cross_login = ProductLogin("identity", cross)
        password = token_urlsafe(24)
        cross_login.provision(str(tenants[0]), str(writers[0]), "foreign-product",
                              rights, password=password)
        cross_token = cross_login.local(str(tenants[0]), "foreign-product", password)["token"]
        def logout():
            for actor in fixture_login.actors:
                if fixture_login.login.resolve(actor.token) is not None:
                    fixture_login.login.logout(actor.token)
                assert fixture_login.login.resolve(actor.token) is None
            cross_login.logout(cross_token)
            assert cross_login.resolve(cross_token) is None
        stack.callback(logout)
        # Distinct approved owner/product pairs match the Developer source API's
        # one active approval per owner. The in-memory entitlement projection is
        # explicitly derived only from these synthetic fixture owners.
        owner_ids = [[owner] + [uuid4() for _ in range(SIZE-1)] for owner in owners]
        eligible = [frozenset(row) for row in owner_ids]
        if product == CUSTOMER:
            intents, old, ancillary = customer_seed(source, tenants, writers, readers, owners)
            table = (product, "support_tickets")
        else:
            intents, old, ancillary = developer_seed(source, tenants, readers, owner_ids, approvers)
            table = (product, "access_requests")
        def root(lane):
            return f"/api/v1/{product}/tenants/{tenants[lane]}"
        down, calls = Event(), []
        source_app = product_app(product, login, source, tenants, eligible, writers, readers, down, calls)
        with _loopback(source_app) as prior, ExitStack() as source_clients:
            source_http = [source_clients.enter_context(Client(base_url=prior, trust_env=False,
                timeout=10, headers=auth_header(token))) for token in tokens]
            prior_receipts = [history(product, root(lane), source_http, ancillary, tenants, owners, readers, lane)
                              for lane in range(2)]
        assert not calls
        before = snapshot(source)
        expected_tables = ({"accounts", "support_tickets", "support_ticket_messages", "audit",
            "notifications", "customer_profiles", "applications", "trial_requests", "service_incidents",
            "ticket_contexts"} if product == CUSTOMER else
            {"accounts", "access_requests", "clients", "api_keys", "webhooks", "audit"})
        assert {name for schema, name in before if schema == product} == expected_tables
        assert all(before[product, name] for name in expected_tables)
        assert len(before[table]) == 2 * SIZE
        partial = rehearse_partial(fresh, pg, source, prefix, product, "audit", before)
        pg("pg_dump", "-Fc", "--schema="+product, "-f", "reviewed-business.dump", prefix+"_source")
        pg("pg_restore", "-e", "-1", "-d", prefix+"_restore", "reviewed-business.dump")
        assert snapshot(restored) == before
        old_writer = tokens[0]
        login, renewed, auth_databases = fixture_login.recover(fresh, pg, stack, service_partial=partial)
        tokens = [renewed[token] for token in tokens]
        with restored.begin() as db:
            db.exec_driver_sql("REVOKE CONNECT ON DATABASE " + prefix + "_cross FROM PUBLIC")
        runtime = stack.enter_context(restricted(restored))
        with runtime.connect() as db:
            for name in (prefix+"_cross", partial, *auth_databases):
                assert db.scalar(text("SELECT has_database_privilege(current_user,:db,'CONNECT')"),
                                 {"db": name}) is False
        down, calls = Event(), []
        args = (product, login, runtime, tenants, eligible, writers, readers, down, calls)
        app = product_app(*args)
        origin = stack.enter_context(_loopback(app))
        if native_http_login:
            native = fixture_login.rotate_native(origin)
            tokens = [native[token] for token in tokens]
        clients = [stack.enter_context(Client(base_url=origin, trust_env=False,
                    timeout=10, headers=auth_header(token))) for token in tokens]
        for lane in range(2):
            assert history(product, root(lane), clients, ancillary, tenants, owners, readers, lane) == prior_receipts[lane]
            checked(clients[3*(1-lane)].get(root(lane)+("/profile" if product == CUSTOMER else "/keys")), 403)
        assert not calls and snapshot(restored) == before
        def action(lane):
            return root(lane)+("/ticket-assignment" if product == CUSTOMER else
                              "/clients/staged-registrations")
        def query(intent):
            return ({"number": intent["ticket_number"]} if product == CUSTOMER else
                    {key: intent[key] for key in ("request_id", "client_id")})
        def recovery(lane, intent):
            return action(lane)+"/receipt", query(intent)
        def retrieve(client, lane, intent, status=200):
            path, params = recovery(lane, intent)
            return checked(client.get(path, params=params), status)
        def prepare(client, lane, intent, status=200):
            if product == CUSTOMER:
                return checked(client.get(action(lane), params=query(intent)), status)
            return checked(client.get(root(lane)+"/clients/approval",
                                      params={"request_id": intent["request_id"]}), status)

        first = intents[0][0]
        with Client(base_url=origin, trust_env=False) as anonymous:
            path, params = recovery(0, first)
            checked(anonymous.get(path, params=params), 401)
            checked(anonymous.get(path, params=params, headers=auth_header(cross_token)), 401)
            checked(anonymous.get(path, params=params, headers=auth_header(old_writer)), 401)
        retrieve(clients[3], 0, first, 403)
        retrieve(clients[2], 0, first, 403)
        if product == CUSTOMER:
            prepare(clients[0], 0, intents[1][0], 404)
            # A member can see its synthetic public message, never the internal note.
            row = checked(clients[2].get(root(0)+"/tickets/"+first["ticket_id"]))
            assert len(row["messages"]) == 1 and row["messages"][0]["is_internal"] is False
            assert row["messages"][0]["body"] == "Synthetic public 0-0"
        else:
            prepare(clients[0], 0, intents[1][0], 404)
        with _loopback(product_app(*args, expired=True)) as expired:
            path, params = recovery(0, first)
            with Client(base_url=expired, trust_env=False, headers=auth_header(tokens[0])) as client:
                checked(client.get(path, params=params), 403)
        assert not calls and snapshot(restored) == before

        receipts = [[], []]
        def write(lane, i):
            client, intent = clients[lane*3], intents[lane][i]
            started = perf_counter()
            reviewed = prepare(client, lane, intent)
            if product == CUSTOMER:
                assert reviewed == intent
            else:
                assert reviewed == {k: intent[k] for k in
                    ("request_id", "tenant_id", "owner_user_id", "requested_product", "scopes")}
            result = checked(client.post(action(lane), json=intent))
            if product == CUSTOMER:
                assert result == claim_receipt(intent)
            else:
                assert UUID(result["id"]).version == 4
                assert result == {**intent, "id": result["id"], "active": False,
                                  "credential_issued": False}
            assert retrieve(client, lane, intent) == result
            receipts[lane].append(result)
            return (perf_counter()-started)*1000

        def read(lane, i):
            client = clients[lane*3+1]
            # Customer's final seeded ticket is retained pending for the outage
            # negative, not counted as a previously committed receipt.
            for index in reader_indices(i, lane, SIZE-1 if product == CUSTOMER else SIZE):
                intent, expected = intents[lane][index], old[lane][index-ROUNDS]
                started = perf_counter()
                assert retrieve(client, lane, intent) == expected
                yield (perf_counter()-started)*1000

        writes, reads = measure_batches(write, read, reverse=reverse)
        final = snapshot(restored)
        saved = [row for lane in receipts for row in lane]
        assert len(saved) == 2 * ROUNDS
        if product == CUSTOMER:
            assert reconcile_claims(before, final, saved) == len(saved)
        else:
            from .developer_stage_delta import stage_delta
            expected = [(row, str(writers[lane]), stage_event(row))
                        for lane in range(2) for row in receipts[lane]]
            assert stage_delta(before, final, expected) == len(saved)
            # Historical disabled artifacts remain byte-exact; no new key or
            # hook may be introduced by the non-issuing staging workflow.
            for table_name in ("api_keys", "webhooks"):
                assert len(final[(product, table_name)]) == 2
                assert final[(product, table_name)] == before[(product, table_name)]
            assert all(row["revoked_at"] for row in map(json.loads, final[(product, "api_keys")]))
            assert all(not row["active"] for row in map(json.loads, final[(product, "webhooks")]))
        # Exactly one review and one commit-time provider check per writer;
        # all 384 historical reads (and every new receipt) are provider-free.
        wanted = [(tenants[lane], writers[lane] if product == CUSTOMER else owner_ids[lane][i], False)
                  for lane in range(2) for i in range(ROUNDS) for _ in range(2)]
        from collections import Counter
        assert Counter(calls) == Counter(wanted)
        down.set()
        for lane in range(2):
            client, peer = clients[lane*3:lane*3+2]
            for row in receipts[lane]:
                assert retrieve(client, lane, row) == row
                retrieve(peer, lane, row, 409 if product == CUSTOMER else 404)
                payload = {key: row[key] for key in intents[lane][0]}
                if product == CUSTOMER:
                    checked(client.post(action(lane), json=payload), 409)
                else:
                    assert checked(client.post(action(lane), json=payload)) == row
                    checked(client.post(action(lane), json=payload | {"name": "Contradictory stage"}), 409)
            if product == CUSTOMER:
                prepare(client, lane, intents[lane][-1], 503)
            else:
                checked(client.post(action(lane), json=intents[lane][-1] |
                                    {"client_id": f"fixture.uncreated.{lane}"}), 503)
        assert Counter(calls) == Counter(wanted + [
            (tenants[lane], writers[lane] if product == CUSTOMER else owner_ids[lane][-1], True)
            for lane in range(2)])
        assert snapshot(restored) == final and snapshot(source) == before
        auth_events = fixture_login.retire()
        retrieve(clients[0], 0, first, 401)
        assert snapshot(restored) == final
        report = evidence(writes, reads, reverse=reverse, secured=secured)
        report.update(product=product, tenants=2, seeded_per_tenant=SIZE,
                      historical_receipts_per_tenant=len(old[0]), exact_new_receipts=len(saved),
                      enrolled_actors=len(tokens) if secured else 0,
                      incomplete_archive_rejected=True, simulated_outage_checks=2,
                      service_tables=len(expected_tables), ancillary_history_receipts=len(prior_receipts),
                      complete_auth_restore=True, incomplete_auth_quarantined=True,
                      retired_source_sessions=True, auth_source_unchanged=True,
                      native_http_login=native_http_login,
                      native_http_actor_count=len(fixture_login.actors) if native_http_login else 0,
                      restored_actor_count=len(fixture_login.actors),
                      reconciled_security_events=auth_events)
        print(json.dumps(report, sort_keys=True), flush=True)
        assert report["within_bounds"]


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("Acceptance assertions must remain enabled")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("product", choices=(CUSTOMER, DEVELOPER))
    parser.add_argument("--native-http-login", action="store_true")
    args = parser.parse_args()
    for secured in (False, True):
        for reverse in (False, True):
            exercise(args.product, secured=secured, reverse=reverse,
                     native_http_login=args.native_http_login)
