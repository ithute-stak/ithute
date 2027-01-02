"""Bounded actual restored local catalog/asset workflows on synthetic fixtures.

No real payment, catalog publication, hardware observation, device command or
external provider. Only fresh disposable PostgreSQL and actual loopback APIs.
"""
import argparse
from contextlib import ExitStack
from datetime import datetime, timedelta, timezone
import json
from secrets import token_urlsafe
from threading import Event
from time import perf_counter, time
from uuid import UUID, uuid4

from fastapi.responses import JSONResponse
from httpx import Client
from sqlalchemy import select, text
from sqlalchemy.orm import sessionmaker

from ithute_shared.licensing import ProductLicenses, Subscription
from ithute_shared.login import ProductLogin, initialize as initialize_login
from .measure_tenant_sessions import _loopback
from .rehearse import disposable, snapshot
from .reviewed_workload import ROUNDS, evidence, measure_batches, reader_indices
from .composite_fixture_login import CompositeFixtureLogin
from .workload_archive import rehearse_partial

SIZE = 512
STAMP = datetime(2026, 1, 1, tzinfo=timezone.utc)


def prohibit(*args):
    raise AssertionError("Unexpected external or commercial action")


def checked(response, status=200):
    assert response.status_code == status, (response.request.method, response.request.url.path,
                                            response.status_code)
    if status == 200:
        assert "no-store" in response.headers["cache-control"]
    return response.json()


def billing_seed(engine, tenants, writers, reviewers):
    from ithute_billing import database as m
    from ithute_billing.catalog import DEFAULT_PLANS
    from ithute_billing.catalog_proposal_terms import review
    from ithute_billing.models import (BillingPlan, SubscriptionStatus, UsageSnapshot,
        BillingInvoice, InvoiceStatus, BillingPaymentEvent)
    from ithute_billing.plan_drafts import _terms
    from ithute_billing.service import Billing

    m.initialize(engine)
    m.provision_catalog_proposals(engine)
    m.provision_drafts(engine)
    history = [[], []]
    planned = [[], []]
    with sessionmaker(engine)() as db:
        service = Billing(prohibit)
        service.ensure_default_plans(db)
        base = db.scalar(select(BillingPlan).where(BillingPlan.code == "starter"))
        for tenant in tenants:
            sub = service.assign_subscription(db, tenant, base, SubscriptionStatus.trialing)
            db.flush()
            usage = UsageSnapshot(tenant_id=tenant, mailboxes=2, domains=1,
                storage_bytes=256, period_start=sub.current_period_start,
                period_end=sub.current_period_end)
            db.add(usage)
            db.flush()
            invoice = BillingInvoice(tenant_id=tenant, subscription_id=sub.id,
                usage_snapshot_id=usage.id, invoice_number="fixture-"+str(tenant),
                currency="LSL", subtotal_minor=100, total_minor=100, status=InvoiceStatus.draft,
                period_start=sub.current_period_start, period_end=sub.current_period_end)
            db.add(invoice); db.flush()
            db.add(BillingPaymentEvent(provider="fixture", event_id="fixture-"+str(tenant),
                event_type="synthetic.unverified", payload_hash="0"*64, signature_valid=False,
                processed=False, tenant_id=tenant, invoice_id=invoice.id))
        plan = BillingPlan(**dict(DEFAULT_PLANS[0], code="fixture", name="Fixture catalog",
            customer_visible=True, lifecycle_state="sellable", is_active=True))
        db.add(plan); db.flush()
        source = dict(code=plan.code, name=plan.name, currency=plan.currency, terms_digest=_terms(plan))
        proposals, decisions = [], []
        for lane, tenant in enumerate(tenants):
            for i in range(SIZE + ROUNDS + 1):
                terms = dict(source_plan_id=str(plan.id), name=f"Synthetic proposal {lane}-{i}",
                    monthly_minor=12500+i, mailboxes=i%10+1, domains=i%3+1, minimum_months=12)
                value = review(str(tenant), str(writers[lane]), source, terms)
                if i >= SIZE:
                    planned[lane].append((terms, value))
                    continue
                instant = STAMP + timedelta(seconds=i)
                proposals.append(dict(tenant_id=tenant, proposal_id=UUID(value["proposal_id"]),
                    snapshot=value, created_at=instant))
                outcome = "approved" if i % 2 else "rejected"
                decisions.append(dict(tenant_id=tenant, proposal_id=UUID(value["proposal_id"]),
                    reviewer=str(reviewers[lane]), outcome=outcome, review=value["review"],
                    created_at=instant+timedelta(seconds=1)))
                history[lane].append({**value, "status": outcome, "reviewer": str(reviewers[lane])})
        db.execute(m.proposals.insert(), proposals)
        db.execute(m.decisions.insert(), decisions)
        db.commit()
    return history, planned


def hardware_seed(engine, tenants, readers, writers):
    from .hardware_reviewed_workload_delta import expected_id
    from ithute_hardware import storage as m

    m.initialize(engine)
    history, planned = [[], []], [[], []]
    directory, equipment, audits = {}, [], []
    for lane, tenant in enumerate(tenants):
        for i in range(SIZE+ROUNDS+1):
            server, event = uuid4(), uuid4()
            tag, name = f"FIXTURE-{lane}-{i}", f"Synthetic station {lane}-{i}"
            directory[tenant, server] = name
            actor = readers[lane] if i < SIZE else writers[lane]
            key = expected_id(tenant, actor, server, tag, name)
            query = {"server_id": str(server), "tag": tag}
            reviewed = {"tenant_id": str(tenant), "equipment_id": key, **query, "name": name}
            if i >= SIZE:
                planned[lane].append((query, reviewed))
                continue
            equipment.append(dict(id=UUID(key), tenant_id=tenant, server_id=server, tag=tag,
                name=name, retired=False, maintenance_until=None, last_seen=None))
            audits.append(dict(id=event, equipment_id=UUID(key), actor=actor, action="register",
                reference=UUID(key), created_at=STAMP + timedelta(seconds=i)))
            history[lane].append({**reviewed, "registered": True, "audit_id": str(event)})
    with engine.begin() as db:
        db.execute(m.Account.__table__.insert(), [{"tenant_id": tenant} for tenant in tenants])
        db.execute(m.Equipment.__table__.insert(), equipment)
        db.execute(m.Audit.__table__.insert(), audits)
    return history, planned, directory


def run(product, *, secured, reverse, native_http_login=False):
    if product == "billing":
        from .billing_catalog_acceptance import restricted, submitted, decided
        from .billing_catalog_delta import validate_delta
        from ithute_billing import create_app

        prefix, restore_db, cross_name = "catalog", "catalog_restored", "catalog_other_auth"
        grants = ["billing.read", "billing.manage"]
        reader_grants = grants
        limited_grants = grants[:1]
        caps = {"billing.read": "read", "billing.manage": "manage"}
        table, omission, endpoint = "catalog_proposals_v1", "catalog_proposal_decisions_v1", "catalog-proposals"
    else:
        from .hardware_registration_browser import restricted
        from .hardware_reviewed_workload_delta import exact_registrations
        from ithute_hardware import create_app
        from ithute_hardware.service import Binding, Hardware, VerifiedReading

        prefix, restore_db, cross_name = "hardware_registration", "hardware_registration_restore", "hardware_registration_cross"
        grants = ["platform.owner", "hardware.read", "hardware.manage"]
        reader_grants = [*grants, "hardware.collect"]
        limited_grants = grants[:2]
        caps = {"hardware.read": "view", "hardware.manage": "manage", "hardware.collect": "manage"}
        table, omission, endpoint = "equipment", "audit", "registration-review"

    with disposable() as (fresh, pg), ExitStack() as stack:
        source, restored, auth, cross = [fresh(n) for n in
            (prefix+"_source", restore_db, prefix+"_auth", cross_name)]
        for engine in (source, restored, auth, cross):
            stack.callback(engine.dispose)
        tenants, writers, reviewers = [[uuid4(), uuid4()] for _ in range(3)]
        fixture_login = CompositeFixtureLogin(product, auth, secured=secured)
        login = fixture_login.login
        writer_tokens = [fixture_login.provision_and_sign_in(org, actor, "writer", grants)
                         for org, actor in zip(tenants, writers)]
        if secured:
            # Distinct synthetic policy actors represent historical approval
            # authority without expanding any business operator's direct grants.
            for org in tenants:
                fixture_login.provision_and_sign_in(org, uuid4(), "policy-maker", ["guard.request"])
                fixture_login.provision_and_sign_in(org, uuid4(), "policy-approver", ["guard.review"])
        reviewer_tokens = [fixture_login.provision_and_sign_in(org, actor, "reviewer", reader_grants)
                           for org, actor in zip(tenants, reviewers)]
        limited = fixture_login.provision_and_sign_in(tenants[0], uuid4(), "limited", limited_grants)
        initialize_login(cross, "identity")
        other = ProductLogin("identity", cross)
        password = token_urlsafe(24)
        other.provision(str(tenants[0]), str(writers[0]), "foreign-product", grants, password=password)
        cross_token = other.local(str(tenants[0]), "foreign-product", password)["token"]

        def logout():
            # Includes the distinct historical policy actors, including any
            # fresh tokens issued before an assertion interrupted recovery.
            for actor in fixture_login.actors:
                fixture_login.login.logout(actor.token)
                assert fixture_login.login.resolve(actor.token) is None
            other.logout(cross_token)
            assert other.resolve(cross_token) is None
        stack.callback(logout)

        callbacks, down, lost_responses = [], Event(), set()
        if product == "billing":
            history, planned = billing_seed(source, tenants, writers, reviewers)
        else:
            history, planned, directory = hardware_seed(source, tenants, reviewers, writers)

            def lookup(tenant, server):
                callbacks.append((tenant, server))
                if down.is_set():
                    raise OSError("Synthetic binding directory unavailable")
                name = directory.get((tenant, server))
                return Binding(tenant, server, name) if name else None

            # Only the two selected prior fixtures can return simulated readings,
            # and only before restore. The runtime adapter is prohibition-only.
            allowed = {(tenants[lane], UUID(history[lane][0]["server_id"])) for lane in range(2)}

            def source_reading(tenant, server):
                assert (tenant, server) in allowed
                return VerifiedReading(tenant, server, str(server), uuid4().hex, int(time())-60,
                    {"schema_version": 1, "thermal": {"zones_seen": 1, "max_celsius": 91},
                     "memory": {"total_kb": 100, "available_kb": 40}})

        def app(db, *, licensed=True, collect=False, lose_first=False, source_meter=False):
            if product == "billing":
                from ithute_billing.usage import Usage

                def meter(tenant):
                    assert source_meter and tenant in tenants
                    return Usage(tenant=tenant, mailboxes=2, domains=1, allocated_storage_bytes=256,
                        api_keys=0, hosted_projects=0, hosting_storage_bytes=0, hosting_database_count=0,
                        hosting_database_storage_bytes=0, hosting_source_storage_bytes=0)

                instance = create_app(verify=login, sessions=sessionmaker(db),
                    meter=meter if source_meter else prohibit, plan_drafts=True, catalog_proposals=True)
            else:
                instance = create_app(verify=login, service=Hardware(sessionmaker(db), lookup,
                                      source_reading if collect else prohibit))
            ProductLicenses(product, {"fixture": {product: sorted(set(caps.values()))}},
                [Subscription(str(org), "fixture", "active", 0,
                    int(time())+1800 if licensed else 1) for org in tenants], required=caps).install(instance)
            if lose_first:
                @instance.middleware("http")
                async def lost(request, call_next):
                    response = await call_next(request)
                    key = request.url.path
                    if (request.method == "POST" and key in {path(0), path(1)}
                            and response.status_code == 200 and key not in lost_responses):
                        lost_responses.add(key)
                        return JSONResponse({"detail": "Synthetic unavailable reply after local commit"},
                                            status_code=503)
                    return response
            return instance

        def client(origin, token=None):
            headers = {"Authorization": "Bearer "+token} if token else {}
            return stack.enter_context(Client(base_url=origin, headers=headers, trust_env=False, timeout=10))

        def root(lane):
            return f"/api/v1/{product}/tenants/{tenants[lane]}"

        def path(lane):
            return root(lane)+"/"+endpoint

        def get_receipt(c, lane, record, status=200):
            query = {"proposal_id": record["proposal_id"]} if product == "billing" else {
                k: record[k] for k in ("server_id", "tag")}
            return checked(c.get(path(lane)+"/receipt", params=query), status)

        prior_aux = []
        if product == "billing":
            # Save the additional modeled plan-draft history through the actual
            # source API using only the explicit synthetic meter above.
            with _loopback(app(source, source_meter=True)) as origin:
                for lane in range(2):
                    base = root(lane)+"/plan-draft"
                    with Client(base_url=origin, trust_env=False, headers={
                        "Authorization": "Bearer "+writer_tokens[lane]}, timeout=10) as prior:
                        review = checked(prior.get(base))
                        assert review["revision"] == 0 and review["meter_available"] is True
                        option = next(row for row in review["items"] if row["code"] == "fixture")
                        receipt = checked(prior.post(base, json={"revision": 0,
                            "plan_id": option["plan_id"], "review": option["review"]}))
                        assert receipt == {"product": product, "tenant_id": str(tenants[lane]),
                            "revision": 1, "plan_id": option["plan_id"], "review": option["review"]}
                        assert checked(prior.get(base+"/status")) == receipt
                        prior_aux.append(receipt)
        else:
            # These are actual source service readings/incidents from synthetic
            # adapters rather than asserting against empty historical tables.
            with _loopback(app(source, collect=True)) as origin:
                for lane in range(2):
                    with Client(base_url=origin, trust_env=False, headers={
                        "Authorization": "Bearer "+reviewer_tokens[lane]}, timeout=10) as prior:
                        item = root(lane)+"/equipment/"+history[lane][0]["equipment_id"]
                        checked(prior.post(item+"/collect"))
                        detail = checked(prior.get(item))
                        assert len(detail["readings"]) == len(detail["incidents"]) == 1
                        assert get_receipt(prior, lane, history[lane][0]) == history[lane][0]
                        prior_aux.append(detail)

        before = snapshot(source)
        actual_tables = {name for schema, name in before if schema == product}
        expected_tables = ({"billing_plans", "tenant_subscriptions", "usage_snapshots",
            "billing_invoices", "billing_payment_events", "plan_draft_history_v1",
            "catalog_proposals_v1", "catalog_proposal_decisions_v1"} if product == "billing" else
            {"accounts", "equipment", "readings", "incidents", "audit"})
        assert actual_tables == expected_tables
        assert all(before[product, name] for name in expected_tables)
        assert len(before[product, table]) == SIZE*2
        assert before[product, omission]
        partial = rehearse_partial(fresh, pg, source, prefix, product, omission, before)
        pg("pg_dump", "-Fc", "--schema="+product, "-f", "reviewed-workload.dump", prefix+"_source")
        pg("pg_restore", "-e", "-1", "-d", restore_db, "reviewed-workload.dump")
        assert snapshot(restored) == before
        # No source identity connection is used by the restored service.
        # Independently restore its full login/Security store and obtain fresh
        # scoped credentials. Quarantine either incomplete store before runtime.
        old_writer = writer_tokens[0]
        login, renewed, auth_databases = fixture_login.recover(fresh, pg, stack, service_partial=partial)
        writer_tokens = [renewed[token] for token in writer_tokens]
        reviewer_tokens = [renewed[token] for token in reviewer_tokens]
        limited = renewed[limited]
        with restored.begin() as db:
            db.exec_driver_sql("REVOKE CONNECT ON DATABASE "+cross_name+" FROM PUBLIC")
        runtime = stack.enter_context(restricted(restored))
        with runtime.connect() as db:
            if product == "billing":
                # New draft history remains read-only for this catalog runtime.
                for op in ("INSERT", "UPDATE", "DELETE", "TRUNCATE"):
                    assert not db.scalar(text("SELECT has_table_privilege(current_user,'billing.plan_draft_history_v1',:op)"), {"op": op})
            for name in (cross_name, partial, *auth_databases):
                assert db.scalar(text("SELECT has_database_privilege(current_user,:db,'CONNECT')"),
                    {"db": name}) is False
        with _loopback(app(runtime, licensed=False)) as expired_origin:
            with Client(base_url=expired_origin, trust_env=False, headers={
                "Authorization": "Bearer "+writer_tokens[0]}, timeout=10) as expired:
                get_receipt(expired, 0, history[0][0], 403)
        origin = stack.enter_context(_loopback(app(runtime, lose_first=True)))
        if native_http_login:
            native = fixture_login.rotate_native(origin)
            writer_tokens = [native[token] for token in writer_tokens]
            reviewer_tokens = [native[token] for token in reviewer_tokens]
            limited = native[limited]
        makers = [client(origin, token) for token in writer_tokens]
        deciders = [client(origin, token) for token in reviewer_tokens]
        anon, foreign_product, readonly = [client(origin, token) for token in (None, cross_token, limited)]
        # Denial paths target genuine reviewed and historical values.
        get_receipt(anon, 0, history[0][0], 401)
        get_receipt(client(origin, old_writer), 0, history[0][0], 401)
        get_receipt(foreign_product, 0, history[0][0], 401)
        get_receipt(makers[1], 0, history[0][0], 403)
        get_receipt(makers[1], 1, history[0][0], 404)
        if product == "billing":
            get_receipt(readonly, 0, history[0][0], 403)
        else:
            # Historical Hardware receipt is bound to the exact operator.
            get_receipt(makers[0], 0, history[0][0], 404)
        # Reopen each ancillary history via its actual scoped API, not just
        # compare table bytes. Billing's restored draft status must need no meter.
        for lane in range(2):
            if product == "billing":
                path_aux = root(lane)+"/plan-draft/status"
                assert checked(makers[lane].get(path_aux)) == prior_aux[lane]
                checked(deciders[lane].get(path_aux), 409)
                checked(makers[1-lane].get(path_aux), 403)
            else:
                path_aux = root(lane)+"/equipment/"+history[lane][0]["equipment_id"]
                assert checked(deciders[lane].get(path_aux)) == prior_aux[lane]
                checked(deciders[1-lane].get(path_aux), 403)
        assert snapshot(restored) == before

        def preview(lane, index):
            data, expected = planned[lane][index]
            suffix = "/preview" if product == "billing" else ""
            actual = checked(makers[lane].get(path(lane)+suffix, params=data))
            assert actual == expected
            return actual

        first = preview(0, 0)
        if product == "billing":
            checked(readonly.post(path(0), json=submitted(first)), 403)
            checked(makers[0].post(path(0), json=submitted(first)|{"review": "0"*64}), 409)
        else:
            checked(readonly.post(path(0), json=first), 403)
            checked(makers[0].post(path(0), json=first|{"name": "Changed review"}), 409)
        assert snapshot(restored) == before
        completed = [[], []]

        def write(lane, index):
            start = perf_counter()
            reviewed = preview(lane, index)
            maker, reviewer = makers[lane], deciders[lane]
            p = path(lane)
            if product == "billing":
                pending = {**reviewed, "status": "pending", "reviewer": None}
                submission = maker.post(p, json=submitted(reviewed))
                if index == (ROUNDS-1 if reverse else 0):
                    checked(submission, 503)
                else:
                    assert checked(submission) == pending
                assert get_receipt(maker, lane, reviewed) == pending
                outcome = "approved" if index % 2 else "rejected"
                final = {**reviewed, "status": outcome, "reviewer": str(reviewers[lane])}
                assert checked(reviewer.post(p, json=decided(reviewed, outcome))) == final
                assert get_receipt(maker, lane, reviewed) == final
                completed[lane].append((reviewed, final))
            else:
                submission = maker.post(p, json=reviewed)
                if index == (ROUNDS-1 if reverse else 0):
                    checked(submission, 503)
                    final = get_receipt(maker, lane, reviewed)
                else:
                    final = checked(submission)
                assert {k: final[k] for k in reviewed} == reviewed
                assert final["registered"] is True and UUID(final["audit_id"]).int
                assert get_receipt(maker, lane, final) == final
                completed[lane].append((reviewed, final))
            return (perf_counter()-start)*1000

        def read(lane, round_index):
            for index in reader_indices(round_index, lane, SIZE):
                start = perf_counter()
                want = history[lane][index]
                assert get_receipt(deciders[lane], lane, want) == want
                yield (perf_counter()-start)*1000

        writes, reads = measure_batches(write, read, reverse=reverse)
        assert all(len(row) == ROUNDS for row in completed)
        assert lost_responses == {path(0), path(1)}
        after = snapshot(restored)
        if product == "billing":
            all_reviews = [review for row in completed for review, _ in row]
            all_decisions = [dict(tenant_id=final["tenant_id"], proposal_id=final["proposal_id"],
                reviewer=final["reviewer"], outcome=final["status"], review=final["review"])
                for row in completed for _, final in row]
            assert validate_delta(before, after, all_reviews, all_decisions) == (2*ROUNDS, 2*ROUNDS)
        else:
            assert exact_registrations(before, after, [(v, str(writers[lane]))
                for lane, row in enumerate(completed) for _, v in row]) == 2*ROUNDS

        # Read-only recovery and exact replay with unavailable binding directory.
        # Billing's noncommercial workflow must never consult its meter.
        seen = len(callbacks)
        down.set()
        for lane, row in enumerate(completed):
            for reviewed, final in row:
                assert get_receipt(makers[lane], lane, reviewed) == final
                if product == "billing":
                    assert checked(makers[lane].post(path(lane), json=submitted(reviewed))) == final
                    assert checked(deciders[lane].post(path(lane),
                        json=decided(reviewed, final["status"]))) == final
                else:
                    assert checked(makers[lane].post(path(lane), json=reviewed)) == final
        assert len(callbacks) == seen
        reviewed, final = completed[0][0]
        if product == "billing":
            checked(makers[0].post(path(0), json=decided(reviewed, final["status"])), 403)
            inverse = "rejected" if final["status"] == "approved" else "approved"
            checked(deciders[0].post(path(0), json=decided(reviewed, inverse)), 409)
        else:
            data, _ = planned[0][ROUNDS]
            checked(makers[0].get(path(0), params=data), 503)
            get_receipt(deciders[0], 0, reviewed, 404)
        assert snapshot(restored) == after and snapshot(source) == before
        auth_events = fixture_login.retire()
        get_receipt(makers[0], 0, history[0][0], 401)
        assert snapshot(restored) == after
        result = evidence(writes, reads, reverse=reverse, secured=secured)
        result.update(product=product, prior_rows=2*SIZE, complete_restore=True,
                      incomplete_restore_quarantined=True, unchanged_source=True,
                      zero_extra_replay_writes=True, full_table_reconciliation=True,
                      committed_lost_replies=len(lost_responses), external_actions=0,
                      complete_auth_restore=True, incomplete_auth_quarantined=True,
                      retired_source_sessions=True, auth_source_unchanged=True,
                      native_http_login=native_http_login,
                      native_http_actor_count=len(fixture_login.actors) if native_http_login else 0,
                      restored_actor_count=len(fixture_login.actors),
                      reconciled_security_events=auth_events, service_tables=len(expected_tables),
                      ancillary_history_receipts=len(prior_aux))
        print(json.dumps(result, sort_keys=True), flush=True)
        assert result["within_bounds"], "Reviewed local workload exceeded bounded thresholds"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("product", choices=("billing", "hardware"))
    parser.add_argument("--native-http-login", action="store_true")
    args = parser.parse_args()
    for secured in (False, True):
        for reverse in (False, True):
            run(args.product, secured=secured, reverse=reverse,
                native_http_login=args.native_http_login)


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("Acceptance assertions must remain enabled")
    main()
