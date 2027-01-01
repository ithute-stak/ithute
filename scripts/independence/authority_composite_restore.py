"""Complete optional organisation and login authority recovery with abandoned SSO flows.

Synthetic repository-owned product login databases only. No actual issuer,
user records, communications, tokens persisted outside the disposable
cluster, or provider contact. Prior role history is created via real local API.
"""
from collections import Counter
from contextlib import ExitStack,contextmanager
from dataclasses import replace
import json
from secrets import token_hex,token_urlsafe
from time import time
from urllib.parse import urlsplit,parse_qs
from unittest.mock import patch

from fastapi.testclient import TestClient
from sqlalchemy import create_engine,text
from sqlalchemy.exc import DBAPIError
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.hazmat.primitives.serialization import Encoding,PublicFormat
from ithute_shared import Lifecycle
from ithute_shared.login import initialize,ProductLogin,fingerprint
from ithute_shared.login.oidc import Identity
from ithute_shared.login.lifecycle import initialize as init_lifecycle
from ithute_shared.login.organisations import Organisations,initialize as init_organisations
from ithute_shared.login.storage import flows
from ithute_shared.security import initialize as init_security,ProductSecurity
from ithute_shared.login.schema_versions import AuthorityMigration, auxiliary_catalog
from ithute_shared.schema_migrations import JOURNAL
from .authority_inventory_delta import review
from . import authority_profile_extensions as extensions
from .native_schema_cycle import exercise as migration_cycle, runtime_history_denied
from .native_schema_rehearsal import apply, connect_runtime, history, permissions, reject, role_before_upgrade
from .rehearse import disposable,snapshot
from .workload_archive import validate_partial_snapshot

TENANTS={"fixture-active-one":True,"fixture-active-two":True,"fixture-paused":False}
ORIGIN="https://fixture-client.invalid"
ISSUER="https://fixture-issuer.invalid"
T0=1800000000


@contextmanager
def restricted(engine,secured,forbidden):
    role,secret="authority_fixture",token_hex(32)
    assert engine.url.host=="127.0.0.1" and engine.url.database=="authority_restore"
    with engine.begin() as db:
        db.exec_driver_sql(f"CREATE ROLE {role} LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT PASSWORD '{secret}'")
        for name in (*forbidden,"authority_restore"):
            db.exec_driver_sql(f"REVOKE CONNECT ON DATABASE {name} FROM PUBLIC")
        db.exec_driver_sql(f"GRANT CONNECT ON DATABASE authority_restore TO {role}")
        grants=["USAGE ON SCHEMA product_login","SELECT ON ALL TABLES IN SCHEMA product_login",
                "UPDATE (failures,retry) ON product_login.accounts","INSERT, DELETE ON product_login.sessions",
                "UPDATE (expires) ON product_login.sessions","DELETE ON product_login.flows",
                "UPDATE (name) ON product_login.organisations"]
        if secured:
            grants+=["INSERT ON product_login.security_events","USAGE ON SEQUENCE product_login.security_events_id_seq",
                     "INSERT, DELETE ON product_login.security_devices","UPDATE (last_step,failures,retry) ON product_login.security_factors"]
        for grant in grants:db.exec_driver_sql(f"GRANT {grant} TO {role}")
    runtime=create_engine(engine.url.set(username=role,password=secret),hide_parameters=True)
    try:
        with runtime.connect() as db:
            assert not db.scalar(text("SELECT rolsuper OR rolcreaterole OR rolcreatedb FROM pg_roles WHERE rolname=current_user"))
            assert not db.scalar(text("SELECT has_schema_privilege(current_user,'product_login','CREATE')"))
            for name in forbidden:
                assert not db.scalar(text("SELECT has_database_privilege(current_user,:n,'CONNECT')"),{"n":name})
            for col in ("tenant","subject","permissions","issuer","external_id","active"):
                assert not db.scalar(text("SELECT has_column_privilege(current_user,'product_login.accounts',:c,'UPDATE')"),{"c":col})
            assert not db.scalar(text("SELECT has_column_privilege(current_user,'product_login.organisations','active','UPDATE')"))
        yield runtime
    finally:runtime.dispose()


def app(product,login,extras=()):
    if product=="identity":
        from ithute_identity import create_app
        policy=[(extensions.ACTIVE[0],extensions.WITHDRAWER)] if "withdrawal" in extras else None
        result=create_app(verify=login,lifecycle=Lifecycle(login,reviewed_withdrawals=policy))
    else:
        from ithute_security import create_app
        result=create_app(verify=login)
    if "notices" in extras:
        from ithute_shared.login.notices import ProductInbox
        ProductInbox(login).install(result)
    return result


def checked(r,status=200):
    assert r.status_code==status,(r.request.method,r.request.url.path,r.status_code)
    return r.json() if r.content else None


def auth(t):return {"Authorization":"Bearer "+t}


def split_inventory(store, extras):
    optional={("product_login",name) for name in extensions.extension_tables(extras)}
    assert all(store[key] for key in optional)
    return ({key: rows for key,rows in store.items() if key not in optional},
            {key: store[key] for key in optional})


def auxiliary_state(engine, secured):
    """Preserve the actual protected-event routine, sequence and their ownership."""
    with engine.begin() as db:
        db.exec_driver_sql("SET LOCAL search_path TO pg_catalog")
        definition=auxiliary_catalog(db)
        routine=db.execute(text("""
            SELECT p.proname,pg_get_userbyid(p.proowner),
              ARRAY(SELECT acl::text FROM unnest(p.proacl) AS acl ORDER BY 1)
            FROM pg_proc p JOIN pg_namespace n ON n.oid=p.pronamespace
            WHERE n.nspname='product_login' ORDER BY p.proname
        """)).all()
        sequence=db.execute(text("""
            SELECT c.relname,pg_get_userbyid(c.relowner),
              ARRAY(SELECT acl::text FROM unnest(c.relacl) AS acl ORDER BY 1)
            FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace
            WHERE n.nspname='product_login' AND c.relkind='S' ORDER BY c.relname
        """)).all()
        assert [r[0] for r in routine]==(["protect_events"] if secured else [])
        assert [r[0] for r in sequence]==(["security_events_id_seq"] if secured else [])
        counter=tuple(db.execute(text(
            "SELECT last_value,is_called FROM product_login.security_events_id_seq")).one()) if secured else ()
        return definition,routine,sequence,counter


def exercise(product,secured,extras=()):
    life=product=="identity";root="/api/v1/"+product
    with disposable() as (fresh,pg),ExitStack() as stack:
        source,target,partial,reference_db=[fresh("authority_"+v) for v in ("source","restore","partial","reference")]
        for e in (source,target,partial,reference_db):stack.callback(e.dispose)
        initialize(source,product);init_organisations(source,product)
        if life:init_lifecycle(source,product)
        if secured:init_security(source,product)
        extensions.initialize(source,product,extras)
        signing=rsa.generate_private_key(public_exponent=65537,key_size=2048)
        provider=Identity(ISSUER,"fixture-client",signing.public_key().public_bytes(Encoding.PEM,PublicFormat.SubjectPublicKeyInfo).decode(),ORIGIN)
        seeds={};roles={"observer":[product+".inspect"]}
        def make(engine):
            policy=ProductSecurity(product,engine,roles=roles,secret=lambda t,s,r:seeds.get((t,s,r))) if secured else None
            return ProductLogin(product,engine,security=policy,identity=provider,organisations=Organisations(engine,product))
        login=make(source)
        for t,active in TENANTS.items():
            login.organisations.create(t,"Synthetic "+t)
        credentials={};tokens={};retired=[]
        def signin(c,t,n,instant,*,code=True):
            password=credentials[t,n]
            data=dict(tenant=t,username=n,password=password)
            if secured and code:
                import pyotp
                data["code"]=pyotp.TOTP(seeds[t,n,"fixture-factor"]).at(instant)
            with patch("ithute_shared.security.time",return_value=instant):
                return c.post(root+"/auth/login",json=data)
        with TestClient(app(product,login,extras),base_url=ORIGIN,follow_redirects=False) as c:
            for t,active in TENANTS.items():
                names=(("maker",["guard.request"]),("approver",["guard.review"]),("owner",[product+".read"])) if active and secured else (("owner",[product+".read"]),)
                if "withdrawal" in extras and t==extensions.ACTIVE[0]:
                    names+=((extensions.WITHDRAWER,["identity.manage"]),)
                for n,rights in names:
                    password=token_urlsafe(24);credentials[t,n]=password
                    login.provision(t,n,n,rights,password=password,external_id="synthetic-"+n)
                    if secured:
                        import pyotp
                        seeds[t,n,"fixture-factor"]=pyotp.random_base32()
                        login.security.enroll(t,n,"fixture-factor")
                    tokens[t,n]=checked(signin(c,t,n,T0))["token"]
                if active and secured:
                    path=root+"/tenants/"+t+"/security/requests"
                    req=checked(c.post(path,json={"subject":"owner","role":"observer"},headers=auth(tokens[t,"maker"])),201)
                    checked(c.post(path+"/"+req["id"]+"/decision",json={"approve":True},headers=auth(tokens[t,"maker"])),403)
                    assert checked(c.post(path+"/"+req["id"]+"/decision",json={"approve":True},headers=auth(tokens[t,"approver"])))=={"status":"approved"}
                    # Approval invalidates the target's sessions by design. A
                    # new authenticated operator must acquire the new role
                    # using a fresh authenticator step before inbox actions.
                    revoked=tokens[t,"owner"]
                    retired.append(revoked)
                    assert login.resolve(revoked) is None
                    checked(c.get(root+"/tenants/"+t+"/account",headers=auth(revoked)),401)
                    tokens[t,"owner"]=checked(signin(c,t,"owner",T0+30))["token"]
                    assert tokens[t,"owner"]!=revoked
                    grant=login.resolve(tokens[t,"owner"])
                    assert grant and (grant.tenant,grant.subject)==(t,"owner")
                    assert grant.permissions==frozenset([product+".read",product+".inspect"])
                if not active:
                    active_state=snapshot(source)
                    account=next(r["id"] for r in map(json.loads,active_state["product_login","accounts"])
                                 if r["tenant"]==t and r["subject"]=="owner")
                    login.organisations.set_active(t,False)
                    paused_once=snapshot(source)
                    login.organisations.set_active(t,False)
                    assert snapshot(source)==paused_once
                    assert login.resolve(tokens[t,"owner"]) is None
                    paused_state=snapshot(source)
                    for table in ("sessions","security_devices") if secured else ("sessions",):
                        previous=active_state["product_login",table]
                        wanted=[r for r in previous if json.loads(r)["account"]!=account]
                        assert len(wanted)==len(previous)-1
                        assert Counter(wanted)==Counter(paused_state["product_login",table])
            optional_evidence=extensions.seed(c,login,tokens,signing,extras,root,checked,auth)
            if life:
                # Keep only a synthetic pending ticket fingerprint, not a raw
                # code in any checkpoint or output.
                Lifecycle(login).invite("fixture-active-one","fixture-pending-registration")
            old=c.get(root+"/auth/sso/start",params={"tenant":"fixture-active-one"})
            assert old.status_code==303 and urlsplit(old.headers["location"]).netloc=="fixture-issuer.invalid"
            state=parse_qs(urlsplit(old.headers["location"]).query)["state"][0]
            cookie=c.cookies.get("__Host-"+product+"-login")
            assert cookie
            for t,n in tokens:
                login.logout(tokens[t,n])
                assert login.resolve(tokens[t,n]) is None
        # Explicitly retire the synthetic unfinished callback before capture;
        # the active verifier is not included in even this disposable archive.
        with source.begin() as db:
            assert db.execute(flows.delete().where(flows.c.state==fingerprint(state))).rowcount==1
        before=snapshot(source)
        core,optional=split_inventory(before,extras)
        num=review(core,core,product,secured=secured,lifecycle=life,tenant_states=TENANTS)
        auxiliary=auxiliary_state(source,secured)
        pg("pg_dump","-Fc","--schema=product_login","--exclude-table-data=product_login.organisations",
           "-f","partial-authority.dump","authority_source")
        pg("pg_restore","-e","-1","-d","authority_partial","partial-authority.dump")
        validate_partial_snapshot(before,snapshot(partial),("product_login","organisations"))
        plan=AuthorityMigration(product,secured,extras)
        read_role,secret=role_before_upgrade(source,plan.schema)
        reader=connect_runtime(source,read_role,secret)
        stack.callback(reader.dispose)
        with source.begin() as db:
            for name in ("authority_reference","authority_partial","authority_restore"):
                db.exec_driver_sql(f"REVOKE CONNECT ON DATABASE {name} FROM PUBLIC")
        accounts=list(map(json.loads,before["product_login","accounts"]))
        def reopen(engine):
            persisted=make(engine)
            assert all(persisted.resolve(token) is None for token in (*tokens.values(),*retired))
            with engine.connect() as db:
                states={t:persisted.organisations.active(db,t) for t in TENANTS}
                assert states==TENANTS
                rights={row["id"]:sorted(persisted.security.role_permissions(db,row["id"]))
                        for row in accounts} if secured else {}
                if secured:
                    assert rights=={row["id"]:([product+".inspect"] if TENANTS[row["tenant"]]
                                               and row["subject"]=="owner" else []) for row in accounts}
                for name in ("authority_reference","authority_partial","authority_restore"):
                    assert not db.scalar(text("SELECT has_database_privilege(current_user,:n,'CONNECT')"),{"n":name})
            return states,rights
        _,reference,journal,acl=migration_cycle(plan,plan.prepare_reference,source,reference_db,reader,reopen)
        # An owner must use an explicit transaction, and the existing
        # read-only product role cannot perform any migration.
        with source.connect().execution_options(isolation_level="AUTOCOMMIT") as db:
            with db.begin():
                try:
                    plan.transition(db,reference,1)
                except ValueError:
                    pass
                else:
                    raise AssertionError("Autocommit authority migration accepted")
        try:
            with reader.begin() as db:
                plan.transition(db,reference,1)
        except DBAPIError as error:
            assert getattr(error.orig,"sqlstate",None)=="42501"
        else:
            raise AssertionError("Restricted role applied an authority schema transition")
        assert history(source,plan)==journal
        reject(source,plan,replace(reference,auxiliary="0"*64),lambda db:None)
        reject(source,plan,reference,lambda db:db.exec_driver_sql(
            "UPDATE product_login.deployment SET product='fixture-other'"))
        if secured:
            reject(source,plan,reference,lambda db:db.exec_driver_sql(
                "ALTER FUNCTION product_login.protect_events() SET statement_timeout TO '1s'"))
            reject(source,plan,reference,lambda db:db.exec_driver_sql(
                "ALTER SEQUENCE product_login.security_events_id_seq INCREMENT BY 2"))
        def persisted(engine):
            state=snapshot(engine)
            assert set(key for key in state if key[0]==plan.journal_schema)=={(plan.journal_schema,JOURNAL)}
            assert history(engine,plan)==journal
            return {key:rows for key,rows in state.items() if key[0]!=plan.journal_schema}
        assert persisted(source)==before and auxiliary_state(source,secured)==auxiliary
        pg("pg_dump","-Fc","--schema=product_login","--schema=product_login_schema_history",
           "-f","authority.dump","authority_source")
        pg("pg_restore","-e","-1","-d","authority_restore","authority.dump")
        assert persisted(target)==before and persisted(source)==before
        assert not apply(target,plan,reference,2)
        assert auxiliary_state(target,secured)==auxiliary
        assert permissions(target,plan.schema)==acl
        runtime=stack.enter_context(restricted(target,secured,("authority_source","authority_partial","authority_reference")))
        runtime_history_denied(runtime,plan)
        recovered=make(runtime)
        with patch.object(Identity,"exchange",side_effect=AssertionError("External issuer prohibited")) as exchange:
            with TestClient(app(product,recovered,extras),base_url=ORIGIN,follow_redirects=False) as c:
                assert all(recovered.resolve(token) is None for token in (*tokens.values(),*retired))
                c.cookies.set("__Host-"+product+"-login",cookie)
                checked(c.get(root+"/auth/sso/callback",params={"state":state,"code":"synthetic-abandoned"}),401)
                assert exchange.call_count==0
                for t,active in TENANTS.items():
                    if not active:
                        checked(signin(c,t,"owner",T0+30),401)
                        continue
                    if secured:
                        checked(signin(c,t,"owner",T0+30,code=True),401)
                    result=checked(signin(c,t,"owner",T0+60 if secured else T0+30));token=result["token"]
                    assert token not in (*tokens.values(),*retired)
                    grant=recovered.resolve(token)
                    assert grant and (grant.tenant,grant.subject)==(t,"owner")
                    assert grant.permissions==frozenset([product+".read"]+([product+".inspect"] if secured else []))
                    endpoint=root+"/tenants/"+t
                    organisation=checked(c.get(endpoint+"/organisation",headers=auth(token)))
                    assert organisation==dict(tenant=t,name="Synthetic "+t,product=product)
                    account=checked(c.get(endpoint+"/account",headers=auth(token)))
                    assert account==dict(version=1,product=product,tenant=t,subject="owner",method="password",
                        password_enabled=True,sso_enabled=True,mfa_enrolled=secured,organisation_enabled=True,recovery_enabled=life)
                    # Deny both the paused tenant and the other active tenant.
                    for other in TENANTS:
                        if other != t:
                            checked(c.get(root+"/tenants/"+other+"/organisation",headers=auth(token)),403)
                            checked(c.get(root+"/tenants/"+other+"/account",headers=auth(token)),403)
                    if "notices" in extras:
                        extensions.read_notice(c,root,t,token,optional_evidence[t,"notice"],checked,auth)
                        for other in TENANTS:
                            if other!=t:
                                checked(c.get(root+"/tenants/"+other+"/inbox",headers=auth(token)),403)
                    checked(c.post(root+"/auth/logout",headers=auth(token)))
                    checked(c.get(endpoint+"/account",headers=auth(token)),401)
                if "withdrawal" in extras:
                    tenant=extensions.ACTIVE[0];name=extensions.WITHDRAWER
                    if secured:checked(signin(c,tenant,name,T0),401)
                    token=checked(signin(c,tenant,name,T0+30))["token"]
                    extensions.read_withdrawal(c,root,tenant,token,optional_evidence[tenant,"withdrawal"],checked,auth)
                    checked(c.get(root+"/tenants/"+extensions.ACTIVE[1]+"/withdrawal",headers=auth(token)),403)
                    checked(c.post(root+"/auth/logout",headers=auth(token)))
                    assert recovered.resolve(token) is None
        assert persisted(source)==before and auxiliary_state(source,secured)==auxiliary
        after=persisted(target)
        new_core,new_optional=split_inventory(after,extras)
        assert optional==new_optional
        assert review(core,new_core,product,secured=secured,lifecycle=life,tenant_states=TENANTS)==num
        if secured:
            def indexed(s,table,key):return {r[key]:r for r in map(json.loads,s["product_login",table])}
            accounts=indexed(before,"accounts","id")
            prior_factors=indexed(before,"security_factors","account")
            new_factors=indexed(after,"security_factors","account")
            for key,old_factor in prior_factors.items():
                expected=dict(old_factor)
                if accounts[key]["subject"]=="owner":
                    expected.update(last_step=(T0+(60 if TENANTS[accounts[key]["tenant"]] else 30))//30,failures=0,retry=0)
                elif accounts[key]["subject"]==extensions.WITHDRAWER:
                    expected.update(last_step=(T0+30)//30,failures=0,retry=0)
                assert new_factors[key]==expected
            old_events=indexed(before,"security_events","id")
            final_events=indexed(after,"security_events","id")
            events=[r for k,r in final_events.items() if k not in old_events]
            expected_actors=[(tenant,"owner") for tenant,active in TENANTS.items() if active]
            if "withdrawal" in extras:expected_actors.append((extensions.ACTIVE[0],extensions.WITHDRAWER))
            assert Counter((r["tenant"],r["actor"],r["action"]) for r in events)==Counter(
                (tenant,actor,action) for tenant,actor in expected_actors
                for action in ("factor.failed","login.password","session.logout"))
            with target.connect() as db:
                end=db.execute(text("SELECT last_value,is_called FROM product_login.security_events_id_seq")).one()
                assert end[0]==auxiliary[-1][0]+len(events) and end[1] is True
        print(json.dumps(dict(product=product,security=secured,complete_authority_inventory=num,
            retired_flow_rejected=True,source_unchanged=True,incomplete_registry_rejected=True,
            paused_tenant_denied=True,retired_sessions=True,provider_calls=0,active_tenants=2,
            extension_profile=list(extras),extension_tables=len(optional),
            native_migration_version=2,history_events=len(journal),indexed_queries=len(plan.indexes),
            concurrent_apply_once=True,rollback_reapply=True,exact_restore=True,
            runtime_acl_unchanged=True,authority_auxiliary_preserved=True),sort_keys=True))


if __name__=="__main__":
    import argparse
    if not __debug__:raise RuntimeError("Assertions must remain enabled")
    p=argparse.ArgumentParser();p.add_argument("product",choices=("identity","security"));args=p.parse_args()
    full=("notices","logout_receipts")+(("withdrawal",) if args.product=="identity" else ())
    for mode in (False,True):
        exercise(args.product,mode)
        exercise(args.product,mode,full)
