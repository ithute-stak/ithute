"""Complete optional organisation and login authority recovery with abandoned SSO flows.

Synthetic repository-owned product login databases only. No actual issuer,
user records, communications, tokens persisted outside the disposable
cluster, or provider contact. Prior role history is created via real local API.
"""
from collections import Counter
from contextlib import ExitStack,contextmanager
import json
from secrets import token_hex,token_urlsafe
from time import time
from urllib.parse import urlsplit,parse_qs
from unittest.mock import patch

from fastapi.testclient import TestClient
from sqlalchemy import create_engine,text
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.hazmat.primitives.serialization import Encoding,PublicFormat
from ithute_shared import Lifecycle
from ithute_shared.login import initialize,ProductLogin,fingerprint
from ithute_shared.login.oidc import Identity
from ithute_shared.login.lifecycle import initialize as init_lifecycle
from ithute_shared.login.organisations import Organisations,initialize as init_organisations
from ithute_shared.login.storage import flows
from ithute_shared.security import initialize as init_security,ProductSecurity
from .authority_inventory_delta import review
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


def app(product,login):
    if product=="identity":
        from ithute_identity import create_app
        return create_app(verify=login,lifecycle=Lifecycle(login))
    from ithute_security import create_app
    return create_app(verify=login)


def checked(r,status=200):
    assert r.status_code==status,(r.request.method,r.request.url.path,r.status_code)
    return r.json() if r.content else None


def auth(t):return {"Authorization":"Bearer "+t}


def exercise(product,secured):
    life=product=="identity";root="/api/v1/"+product
    with disposable() as (fresh,pg),ExitStack() as stack:
        source,target,partial=[fresh("authority_"+v) for v in ("source","restore","partial")]
        for e in (source,target,partial):stack.callback(e.dispose)
        initialize(source,product);init_organisations(source,product)
        if life:init_lifecycle(source,product)
        if secured:init_security(source,product)
        provider=Identity(ISSUER,"fixture-client",rsa.generate_private_key(public_exponent=65537,key_size=2048)
            .public_key().public_bytes(Encoding.PEM,PublicFormat.SubjectPublicKeyInfo).decode(),ORIGIN)
        seeds={};roles={"observer":[product+".inspect"]}
        def make(engine):
            policy=ProductSecurity(product,engine,roles=roles,secret=lambda t,s,r:seeds.get((t,s,r))) if secured else None
            return ProductLogin(product,engine,security=policy,identity=provider,organisations=Organisations(engine,product))
        login=make(source)
        for t,active in TENANTS.items():
            login.organisations.create(t,"Synthetic "+t)
        credentials={};tokens={}
        def signin(c,t,n,instant,*,code=True):
            password=credentials[t,n]
            data=dict(tenant=t,username=n,password=password)
            if secured and code:
                import pyotp
                data["code"]=pyotp.TOTP(seeds[t,n,"fixture-factor"]).at(instant)
            with patch("ithute_shared.security.time",return_value=instant):
                return c.post(root+"/auth/login",json=data)
        with TestClient(app(product,login),base_url=ORIGIN,follow_redirects=False) as c:
            for t,active in TENANTS.items():
                names=(("maker",["guard.request"]),("approver",["guard.review"]),("owner",[product+".read"])) if active and secured else (("owner",[product+".read"]),)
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
        num=review(before,before,product,secured=secured,lifecycle=life,tenant_states=TENANTS)
        pg("pg_dump","-Fc","--schema=product_login","--exclude-table-data=product_login.organisations",
           "-f","partial-authority.dump","authority_source")
        pg("pg_restore","-e","-1","-d","authority_partial","partial-authority.dump")
        validate_partial_snapshot(before,snapshot(partial),("product_login","organisations"))
        pg("pg_dump","-Fc","--schema=product_login","-f","authority.dump","authority_source")
        pg("pg_restore","-e","-1","-d","authority_restore","authority.dump")
        assert snapshot(target)==before and snapshot(source)==before
        runtime=stack.enter_context(restricted(target,secured,("authority_source","authority_partial")))
        recovered=make(runtime)
        with patch.object(Identity,"exchange",side_effect=AssertionError("External issuer prohibited")) as exchange:
            with TestClient(app(product,recovered),base_url=ORIGIN,follow_redirects=False) as c:
                assert all(recovered.resolve(token) is None for token in tokens.values())
                c.cookies.set("__Host-"+product+"-login",cookie)
                checked(c.get(root+"/auth/sso/callback",params={"state":state,"code":"synthetic-abandoned"}),401)
                assert exchange.call_count==0
                for t,active in TENANTS.items():
                    if not active:
                        checked(signin(c,t,"owner",T0+30),401)
                        continue
                    checked(signin(c,t,"owner",T0,code=True),401) if secured else None
                    result=checked(signin(c,t,"owner",T0+30));token=result["token"]
                    assert token not in tokens.values()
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
                    checked(c.post(root+"/auth/logout",headers=auth(token)))
                    checked(c.get(endpoint+"/account",headers=auth(token)),401)
        assert snapshot(source)==before
        after=snapshot(target)
        assert review(before,after,product,secured=secured,lifecycle=life,tenant_states=TENANTS)==num
        if secured:
            def indexed(s,table,key):return {r[key]:r for r in map(json.loads,s["product_login",table])}
            accounts=indexed(before,"accounts","id")
            prior_factors=indexed(before,"security_factors","account")
            new_factors=indexed(after,"security_factors","account")
            for key,old_factor in prior_factors.items():
                expected=dict(old_factor)
                if accounts[key]["subject"]=="owner":
                    expected.update(last_step=(T0+30)//30,failures=0,retry=0)
                assert new_factors[key]==expected
            old_events=indexed(before,"security_events","id")
            final_events=indexed(after,"security_events","id")
            events=[r for k,r in final_events.items() if k not in old_events]
            assert Counter((r["tenant"],r["actor"],r["action"]) for r in events)==Counter(
                (tenant,"owner",action) for tenant,active in TENANTS.items() if active
                for action in ("factor.failed","login.password","session.logout"))
        print(json.dumps(dict(product=product,security=secured,complete_authority_inventory=num,
            retired_flow_rejected=True,source_unchanged=True,incomplete_registry_rejected=True,
            paused_tenant_denied=True,retired_sessions=True,provider_calls=0,active_tenants=2),sort_keys=True))


if __name__=="__main__":
    import argparse
    if not __debug__:raise RuntimeError("Assertions must remain enabled")
    p=argparse.ArgumentParser();p.add_argument("product",choices=("identity","security"));args=p.parse_args()
    for mode in (False,True):exercise(args.product,mode)
