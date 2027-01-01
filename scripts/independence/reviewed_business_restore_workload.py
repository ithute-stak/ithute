"""Customer support claims and disabled Developer registrations under restored load.

The only databases are freshly created by disposable(). Every account, approval,
ticket, message and receipt is synthetic. No credential creation, user
communications, payment, webhook delivery or external provider is invoked.
"""
import argparse
from contextlib import ExitStack
from datetime import datetime, timezone, timedelta
import json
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
from .workload_fixture_login import FixtureLogin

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
    return intents, old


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
    return intents, old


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


def exercise(product, *, secured, reverse):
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
        fixture_login = FixtureLogin(product, auth, secured=secured)
        login = fixture_login.login
        tokens = []
        for lane, tenant in enumerate(tenants):
            for label, actor, permissions in (("writer", writers[lane], rights),
                    ("reader", readers[lane], rights), ("owner", owners[lane], member_rights)):
                tokens.append(fixture_login.provision_and_sign_in(tenant, actor, label, permissions))
        initialize_login(cross, "identity")
        cross_login = ProductLogin("identity", cross)
        password = token_urlsafe(24)
        cross_login.provision(str(tenants[0]), str(writers[0]), "foreign-product",
                              rights, password=password)
        cross_token = cross_login.local(str(tenants[0]), "foreign-product", password)["token"]
        def logout():
            for token in tokens:
                login.logout(token)
                assert login.resolve(token) is None
            cross_login.logout(cross_token)
            assert cross_login.resolve(cross_token) is None
        stack.callback(logout)
        # Distinct approved owner/product pairs match the Developer source API's
        # one active approval per owner. The in-memory entitlement projection is
        # explicitly derived only from these synthetic fixture owners.
        owner_ids = [[owner] + [uuid4() for _ in range(SIZE-1)] for owner in owners]
        eligible = [frozenset(row) for row in owner_ids]
        if product == CUSTOMER:
            intents, old = customer_seed(source, tenants, writers, readers, owners)
            table = (product, "support_tickets")
        else:
            intents, old = developer_seed(source, tenants, readers, owner_ids, approvers)
            table = (product, "access_requests")
        before = snapshot(source)
        assert len(before[table]) == 2 * SIZE
        partial = rehearse_partial(fresh, pg, source, prefix, product, "audit", before)
        pg("pg_dump", "-Fc", "--schema="+product, "-f", "reviewed-business.dump", prefix+"_source")
        pg("pg_restore", "-e", "-1", "-d", prefix+"_restore", "reviewed-business.dump")
        assert snapshot(restored) == before
        with restored.begin() as db:
            db.exec_driver_sql("REVOKE CONNECT ON DATABASE " + prefix + "_cross FROM PUBLIC")
        runtime = stack.enter_context(restricted(restored))
        with runtime.connect() as db:
            for name in (prefix+"_cross", partial):
                assert db.scalar(text("SELECT has_database_privilege(current_user,:db,'CONNECT')"),
                                 {"db": name}) is False
        down, calls = Event(), []
        args = (product, login, runtime, tenants, eligible, writers, readers, down, calls)
        app = product_app(*args)
        origin = stack.enter_context(_loopback(app))
        clients = [stack.enter_context(Client(base_url=origin, trust_env=False,
                    timeout=10, headers=auth_header(token))) for token in tokens]
        def root(lane):
            return f"/api/v1/{product}/tenants/{tenants[lane]}"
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
            assert not final[(product, "api_keys")] and not final[(product, "webhooks")]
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
        report = evidence(writes, reads, reverse=reverse, secured=secured)
        report.update(product=product, tenants=2, seeded_per_tenant=SIZE,
                      historical_receipts_per_tenant=len(old[0]), exact_new_receipts=len(saved),
                      enrolled_actors=len(tokens) if secured else 0,
                      incomplete_archive_rejected=True, simulated_outage_checks=2)
        print(json.dumps(report, sort_keys=True), flush=True)
        assert report["within_bounds"]


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("Acceptance assertions must remain enabled")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("product", choices=(CUSTOMER, DEVELOPER))
    args = parser.parse_args()
    for secured in (False, True):
        for reverse in (False, True):
            exercise(args.product, secured=secured, reverse=reverse)
