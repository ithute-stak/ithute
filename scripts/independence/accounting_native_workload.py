"""Installed native Accounting journal, receipt and statement workload.

Only generated synthetic books and authorities in a confined disposable
PostgreSQL cluster. No external account, source data, payment or deployment.
"""
from contextlib import ExitStack
import json
from secrets import token_urlsafe
from tempfile import TemporaryDirectory
from time import perf_counter, time
from unittest.mock import patch

from fastapi.responses import JSONResponse
from httpx import Client, Limits

from ithute_accounting import create_app
from ithute_accounting.ledger.engine import Ledger
from ithute_shared.licensing import ProductLicenses, Subscription
from ithute_shared.login import ProductLogin, initialize

from .accounting_manual_browser import (AUTH, FIRST, ROOT, SECOND, READ, PREPARE, REVIEW,
    fixture, payload, headers, expectation, check_delta)
from .composite_fixture_login import Actor, INITIAL, RECOVERED, restricted_login
from .composite_login_delta import reconcile_retired, validate_inventory
from .composite_native_sessions import NativeRestoredSessions
from .fixture_login import configured_fixture_login
from .measure_tenant_sessions import _loopback
from .rehearse import disposable, snapshot
from .reviewed_workload import ROUNDS, READS_PER_BATCH, evidence, measure_batches
from .workload_archive import validate_partial_snapshot

from .accounting_workload_oracle import HISTORY, WINDOWS, model_statement


def checked(reply, status=200):
    assert reply.status_code == status, reply.status_code
    assert "no-store" in reply.headers["cache-control"]
    return reply.json()


def exercise(*, secured, reverse):
    with disposable() as (fresh, pg), ExitStack() as stack:
        names = ("journal_source", "journal_restore", "journal_auth", "journal_other_auth",
                 "journal_partial", "journal_auth_restore", "journal_auth_partial")
        source, restored, auth, cross, partial, recovered, auth_partial = [fresh(n) for n in names]
        for db in (source, restored, auth, cross, partial, recovered, auth_partial):
            stack.callback(db.dispose)
        work = stack.enter_context(TemporaryDirectory(prefix="accounting-native-"))
        settings, tenant, foreign, charts, directory_tokens, before = fixture(
            source, restored, auth, pg, work, history=HISTORY)
        tenants = (tenant, foreign)
        assert len(before["accounting", "journals"]) == 2*HISTORY
        assert len(before["accounting", "journal_lines"]) == 4*HISTORY

        # Reject the incomplete financial archive, without running any API on it.
        assert source.url.database == names[0] and partial.url.database == names[4]
        pg("pg_dump", "-Fc", "--exclude-table-data=accounting.audit",
           "-f", "partial-books.dump", names[0])
        pg("pg_restore", "-e", "-1", "-d", names[4], "partial-books.dump")
        validate_partial_snapshot(before, snapshot(partial), ("accounting", "audit"))
        with partial.begin() as db:
            db.exec_driver_sql("REVOKE CONNECT ON DATABASE journal_partial FROM PUBLIC, books_api")
        assert snapshot(source) == snapshot(restored) == before

        # Accounting uses an explicit, optional shared authority. Restore the
        # authority independently; no direct source token is reused after restore.
        members = (("clerk", "reviewer", "viewer"), ("foreign-clerk", "foreign", "foreign-viewer"))
        rights = (frozenset((READ, PREPARE)), frozenset((READ, REVIEW)), frozenset((READ,)))
        actors = [[Actor(org, name, name, rights[i], token_urlsafe(24))
                   for i, name in enumerate(members[lane])] for lane, org in enumerate(tenants)]
        all_actors = [actor for lane in actors for actor in lane]
        initialize(auth, "accounting")
        factors = {}
        if secured:
            import pyotp
            from ithute_shared.security import ProductSecurity, initialize as init_security
            init_security(auth, "accounting")
        def security_for(engine):
            return ProductSecurity("accounting", engine, secret=lambda org, subject, ref:
                                   factors.get((org, subject, ref))) if secured else None
        policy = security_for(auth)
        original = configured_fixture_login("accounting", auth, security=policy)
        reference = "disposable-books-factor"
        for actor in all_actors:
            original.provision(actor.tenant, actor.subject, actor.username, sorted(actor.rights),
                               password=actor.password)
            if secured:
                # Adjacent steps can legitimately generate equal codes. Select
                # distinct synthetic ones, never log or persist factor secrets.
                for _ in range(8):
                    seed = pyotp.random_base32()
                    otp = pyotp.TOTP(seed)
                    if otp.at(INITIAL) != otp.at(RECOVERED):
                        break
                else:
                    raise AssertionError("No distinct disposable factor step")
                factors[actor.tenant, actor.subject, reference] = seed
                policy.enroll(actor.tenant, actor.subject, reference)
        def code(actor, at):
            return pyotp.TOTP(factors[actor.tenant, actor.subject, reference]).at(at) if secured else None

        initialize(cross, "developer")
        other_login = ProductLogin("developer", cross)
        other_password = token_urlsafe(24)
        other_login.provision(tenant, "clerk", "clerk", [READ, PREPARE], password=other_password)
        cross_token = other_login.local(tenant, "clerk", other_password)["token"]
        stack.callback(lambda: other_login.logout(cross_token) if other_login.resolve(cross_token) else None)

        committed_lost = []
        def app(login, *, enabled=True, licensed=True, mapped=True, lose=False):
            result = create_app(settings, login=login, manual_journals=enabled)
            ProductLicenses("accounting", {"fixture": {"accounting": ["read", "prepare", "review"]}},
                [Subscription(org, "fixture", "active", 0, int(time())+1500 if licensed else 1)
                 for org in tenants],
                required={READ: "read", **({PREPARE: "prepare", REVIEW: "review"} if mapped else {})}).install(result)
            if lose:
                @result.middleware("http")
                async def unavailable(request, call_next):
                    reply = await call_next(request)
                    if (request.method == "POST" and "/manual-journals" in request.url.path
                            and reply.status_code in (200, 201)):
                        committed_lost.append((request.url.path, reply.status_code))
                        return JSONResponse({"detail": "Synthetic committed unavailable reply"}, 503,
                                            headers={"Cache-Control": "private, no-store"})
                    return reply
            return result

        def transport(origin, actor=None):
            return Client(base_url=origin, headers=headers(actor.token) if actor else {},
                          trust_env=False, follow_redirects=False, timeout=30,
                          limits=Limits(max_keepalive_connections=0))
        with _loopback(app(original)) as origin, transport(origin) as client:
            sessions = NativeRestoredSessions("accounting", client, original.resolve, lambda *_: None)
            for actor in all_actors:
                with patch("ithute_shared.security.time", return_value=INITIAL):
                    sessions.sign_in(actor, code=code(actor, INITIAL))
                sessions.logout(actor)
        old_tokens = tuple(actor.token for actor in all_actors)
        assert all(original.resolve(token) is None for token in old_tokens)
        auth_before = snapshot(auth)
        validate_inventory(auth_before, "accounting", secured=secured, actors=6, reviewers=0)
        pg("pg_dump", "-Fc", "--schema=product_login", "--exclude-table-data=product_login.accounts",
           "-f", "partial-authority.dump", names[2])
        pg("pg_restore", "-e", "-1", "-d", names[6], "partial-authority.dump")
        validate_partial_snapshot(auth_before, snapshot(auth_partial), ("product_login", "accounts"))
        pg("pg_dump", "-Fc", "--schema=product_login", "-f", "books-authority.dump", names[2])
        pg("pg_restore", "-e", "-1", "-d", names[5], "books-authority.dump")
        assert snapshot(auth) == snapshot(recovered) == auth_before
        if secured:
            def sequence(engine):
                with engine.connect() as db:
                    return tuple(db.exec_driver_sql(
                        "SELECT last_value, is_called FROM product_login.security_events_id_seq").one())
            assert sequence(auth) == sequence(recovered)
        runtime = stack.enter_context(restricted_login(recovered, secured=secured,
            forbidden=tuple(n for n in names if n != names[5])))
        login = configured_fixture_login("accounting", runtime, security=security_for(runtime))
        events = []
        def event(actor, action):
            if secured:
                events.append((actor.tenant, actor.subject, action))
        origin = stack.enter_context(_loopback(app(login)))
        lost_origin = stack.enter_context(_loopback(app(login, lose=True)))
        with transport(origin) as client:
            native = NativeRestoredSessions("accounting", client, login.resolve, event)
            for token in old_tokens:
                assert login.resolve(token) is None
                checked(client.get(ROOT+"/session", headers=headers(token)), 401)
            for actor in all_actors:
                with patch("ithute_shared.security.time", return_value=RECOVERED):
                    native.sign_in(actor, code=code(actor, RECOVERED))
                assert actor.token not in old_tokens
                companies = checked(client.get(ROOT+"/companies", headers=headers(actor.token)))
                assert len(companies)==1 and companies[0]["id"]==actor.tenant

            paths = [f"{ROOT}/companies/{org}/manual-journals" for org in tenants]
            statements = [f"{ROOT}/companies/{org}/statements" for org in tenants]
            def statement(client, lane, starts, ends):
                return checked(client.get(statements[lane], params=dict(
                    starts=starts.isoformat(), ends=ends.isoformat())))
            def read_receipt(client, lane, ref, status=200):
                return checked(client.get(paths[lane], params={"reference":ref}), status)

            # Before concurrency, prove independent scope and role and complete
            # prior book history. These assertions deliberately do not treat
            # a simulated license as commercial/provider evidence.
            for lane, (clerk, reviewer, viewer) in enumerate(actors):
                peer = 1-lane
                entry = payload("denied", charts[tenants[lane]], "17")
                with transport(origin, clerk) as maker, transport(origin, reviewer) as approver, transport(origin, viewer) as reader:
                    checked(client.post(paths[lane], json=entry), 401)
                    checked(client.post(paths[lane], json=entry, headers=headers(cross_token)), 401)
                    checked(client.post(paths[lane], json=entry, headers=headers(directory_tokens[clerk.subject])), 401)
                    checked(reader.post(paths[lane], json=entry), 403)
                    checked(maker.post(paths[peer], json=entry), 404)
                    checked(maker.post(paths[lane], json={**entry,"debit_account":charts[tenants[peer]][0]}),409)
                    checked(maker.post(paths[lane], json={**entry,"posted_on":FIRST.ends.isoformat()}),409)
                    checked(reader.get(statements[peer], params={"starts":FIRST.starts,"ends":FIRST.ends}),404)
                    assert read_receipt(approver,lane,"prior")["amount_minor"]==str((lane+1)*100)
                    assert statement(reader,lane,FIRST.starts,FIRST.ends)==model_statement(
                        tenants[lane],lane,FIRST.starts,FIRST.ends)
            assert snapshot(restored) == before
            for settings_flags,status in (({"enabled":False},404),({"licensed":False},403),({"mapped":False},403)):
                with _loopback(app(login, **settings_flags)) as disabled_origin, transport(disabled_origin, actors[0][0]) as denied:
                    checked(denied.post(paths[0],json=payload("denied",charts[tenant],"17")),status)
            assert snapshot(restored) == before
            # Late transaction/review failure must not change any table.
            expected = [{}, {}]
            with transport(origin, actors[0][0]) as maker, transport(origin, actors[0][1]) as approver:
                entry = payload("rollback-review", charts[tenant], "17")
                submit = Ledger.submit
                def fail_submit(ledger, journal):
                    submit(ledger, journal)
                    raise RuntimeError("Synthetic late journal failure")
                with patch.object(Ledger,"submit",fail_submit):
                    assert maker.post(paths[0],json=entry).status_code == 500
                assert snapshot(restored) == before
                pending = checked(maker.post(paths[0],json=entry),201)
                dec = paths[0]+"/"+pending["id"]+"/decision"
                checked(maker.post(dec,json={"reference":entry["reference"],"decision":"approve"}),403)
                saved = snapshot(restored)
                approve = Ledger.approve
                def fail_review(ledger, journal):
                    approve(ledger,journal)
                    raise RuntimeError("Synthetic late review failure")
                with patch.object(Ledger,"approve",fail_review):
                    assert approver.post(dec,json={"reference":entry["reference"],"decision":"approve"}).status_code == 500
                assert snapshot(restored)==saved
                assert read_receipt(approver,0,entry["reference"])==pending
                reason="Synthetic independent correction"
                rejected=checked(approver.post(dec,json={"reference":entry["reference"],"decision":"reject","reason":reason}))
                key,row=expectation(rejected,entry,tenant,actors[0][0].subject,actors[0][1].subject,"rejected",reason)
                expected[0][key]=row

            def write(lane,index):
                org=tenants[lane]
                clerk,reviewer,_=actors[lane]
                entry=payload(f"mixed-{index}",charts[org],"9007199254740993" if index == 0 else str((lane+1)*1000+index+1))
                with transport(origin,clerk) as maker, transport(origin,reviewer) as approver, \
                     transport(lost_origin if index==0 else origin,clerk) as submit_client, \
                     transport(lost_origin if index==0 else origin,reviewer) as decide_client:
                    start=perf_counter()
                    created=submit_client.post(paths[lane],json=entry)
                    if index==0:
                        checked(created,503)
                        pending=read_receipt(approver,lane,entry["reference"])
                    else:
                        pending=checked(created,201)
                        assert read_receipt(approver,lane,entry["reference"])==pending
                    assert pending["status"]=="pending" and pending["submitted_by"]==clerk.subject
                    assert pending["company_id"]==org and all(pending[k]==v for k,v in entry.items())
                    decision=paths[lane]+"/"+pending["id"]+"/decision"
                    body=dict(reference=entry["reference"],decision="approve")
                    checked(maker.post(decision,json=body),403)
                    response=decide_client.post(decision,json=body)
                    posted=read_receipt(approver,lane,entry["reference"])
                    if index==0:
                        checked(response,503)
                    else:
                        assert checked(response)==posted
                    key,row=expectation(posted,entry,org,clerk.subject,reviewer.subject,"posted")
                    duration=(perf_counter()-start)*1000
                    # Deliberate negative replay only after committed readback;
                    # never repeat a write to establish success.
                    checked(maker.post(paths[lane],json=entry),409)
                    checked(maker.post(paths[lane],json={**entry,"amount_minor":"19"}),409)
                    checked(approver.post(decision,json=body),409)
                    checked(approver.post(decision,json={**body,"decision":"reject","reason":"Synthetic conflict"}),409)
                    assert read_receipt(approver,lane,entry["reference"])==posted
                    with transport(origin,actors[1-lane][1]) as outsider:
                        read_receipt(outsider,lane,entry["reference"],404)
                    expected[lane][key]=row
                    return duration

            def read(lane,index):
                samples=[]
                with transport(origin,actors[lane][2]) as reader:
                    for offset in range(READS_PER_BATCH):
                        begins,ends=WINDOWS[(index*5+offset*3+lane)%len(WINDOWS)]
                        start=perf_counter()
                        result=statement(reader,lane,begins,ends)
                        samples.append((perf_counter()-start)*1000)
                        assert result==model_statement(tenants[lane],lane,begins,ends)
                return samples

            writes,reads=measure_batches(write,read,reverse=reverse)
            assert [len(lane) for lane in expected]==[ROUNDS+1,ROUNDS]
            assert len(committed_lost)==4 and sorted(status for _,status in committed_lost)==[200,200,201,201]
            after=snapshot(restored)
            check_delta(before,after,{**expected[0],**expected[1]})
            for lane,org in enumerate(tenants):
                with transport(origin,actors[lane][2]) as reader:
                    for begins,ends in WINDOWS:
                        assert statement(reader,lane,begins,ends)==model_statement(org,lane,begins,ends)
                    for begins,ends in ((SECOND.starts,SECOND.ends),(FIRST.starts,SECOND.ends)):
                        assert statement(reader,lane,begins,ends)==model_statement(
                            org,lane,begins,ends,approved=range(ROUNDS))
            for actor in all_actors:
                native.logout(actor)
                checked(client.get(ROOT+"/companies",headers=headers(actor.token)),401)
            assert snapshot(restored)==after and snapshot(source)==before
        assert snapshot(auth)==auth_before
        reconciled=reconcile_retired(auth_before,snapshot(recovered),product="accounting",
            secured=secured,actors=6,reviewers=0,last_step=RECOVERED//30 if secured else None,
            expected_events=events)
        report=evidence(writes,reads,reverse=reverse,secured=secured)
        report.update(product="accounting",tenants=2,historical_journals_per_tenant=HISTORY,
            native_http_login=True,native_http_actor_count=6,complete_auth_restore=True,
            incomplete_auth_quarantined=True,incomplete_restore_quarantined=True,
            restricted_restored_roles=True,retired_source_sessions=True,auth_source_unchanged=True,
            source_unchanged=True,committed_lost_replies=4,late_rollbacks=2,
            full_table_reconciliation=True,reconciled_security_events=reconciled,external_actions=0)
        print(json.dumps(report,sort_keys=True),flush=True)
        assert report["within_bounds"], "Installed Accounting workload exceeded declared bounds"
