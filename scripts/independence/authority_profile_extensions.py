"""Full optional authority profile on explicit synthetic local stores."""
from secrets import token_urlsafe
from time import time

from sqlalchemy import select

ACTIVE = ("fixture-active-one", "fixture-active-two")
WITHDRAWER = "fixture-withdrawer"


def extension_tables(extras):
    tables = set()
    if "notices" in extras:
        tables.update(("notice_preferences", "notices"))
    if "logout_receipts" in extras:
        tables.add("logout_receipts")
    if "withdrawal" in extras:
        tables.add("identity_withdrawal_receipts_v1")
    return tables


def initialize(engine, product, extras):
    from ithute_shared.login.upgrades import apply
    from ithute_shared.login.withdrawal import initialize as withdrawal

    requested = []
    if "notices" in extras:
        requested += ["notice_preferences", "notices"]
    if "logout_receipts" in extras:
        requested.append("logout_receipts")
    if requested:
        with engine.begin() as db:
            assert apply(db, product, requested) == tuple(requested)
    if "withdrawal" in extras:
        withdrawal(engine)


def seed(client, login, tokens, signing, extras, root, checked, auth):
    """Exercise actual local routes and locally signed event; no provider calls."""
    from ithute_shared.login import fingerprint
    from ithute_shared.login.notices import ProductInbox
    from ithute_shared.login.logout_events import consume
    from ithute_shared.login.storage import sessions
    from ithute_shared.login.withdrawal_policy import validate_receipt

    evidence = {}
    if "notices" in extras:
        inbox = ProductInbox(login)
        for tenant in ACTIVE:
            header = auth(tokens[tenant, "owner"])
            path = root + "/tenants/" + tenant + "/inbox"
            assert checked(client.put(path+"/preferences",params={"enabled":True},headers=header)) == {"enabled":True}
            ident = inbox.post(tenant,"owner","fixture-notice-v1","Synthetic review","Reviewed local record")
            assert inbox.post(tenant,"owner","fixture-notice-v1","Synthetic review","Reviewed local record")==ident
            second=inbox.post(tenant,"owner","fixture-notice-v2","Synthetic follow-up","Second local record")
            assert second and second!=ident
            checked(client.post(path+"/"+ident+"/read",headers=header))
            result=checked(client.get(path,headers=header))
            assert result["enabled"] is True and len(result["items"])==2 and result["more"] is False
            assert {r["id"] for r in result["items"] if r["read_at"] is not None}=={ident}
            assert {(r["id"],r["title"],r["body"]) for r in result["items"]}=={
                (ident,"Synthetic review","Reviewed local record"),
                (second,"Synthetic follow-up","Second local record")}
            evidence[tenant,"notice"]=result
        for tenant,other in (ACTIVE,ACTIVE[::-1]):
            checked(client.get(root+"/tenants/"+other+"/inbox",headers=auth(tokens[tenant,"owner"])),403)

    if "logout_receipts" in extras:
        import jwt
        pending=[login.federated(t,login.identity.issuer,"synthetic-owner",int(time())+240)["token"] for t in ACTIVE]
        now=int(time())
        signed=jwt.encode(dict(iss=login.identity.issuer,aud=login.identity.client_id,sub="synthetic-owner",
            tenant=ACTIVE[0],product=login.product,jti=token_urlsafe(24),iat=now,exp=now+120,
            events={"http://schemas.openid.net/event/backchannel-logout":{}}),
            signing,algorithm="RS256",headers={"typ":"logout+jwt"})
        assert consume(login,ACTIVE[0],signed) is True
        assert consume(login,ACTIVE[0],signed) is False
        with login.engine.connect() as db:
            assert db.scalars(select(sessions.c.fingerprint).where(
                sessions.c.fingerprint.in_([fingerprint(t) for t in pending]))).all()==[fingerprint(pending[1])]
        login.logout(pending[1])
        assert all(login.resolve(t) is None for t in pending)
        with login.engine.connect() as db:
            assert not db.scalars(select(sessions.c.fingerprint).where(
                sessions.c.fingerprint.in_([fingerprint(t) for t in pending]))).all()
        assert all(login.resolve(tokens[t,"owner"]) is not None for t in ACTIVE)

    if "withdrawal" in extras:
        tenant=ACTIVE[0];header=auth(tokens[tenant,WITHDRAWER])
        pending=login.federated(tenant,login.identity.issuer,"synthetic-"+WITHDRAWER,
                                int(time())+240)["token"]
        path=root+"/tenants/"+tenant+"/withdrawal"
        current=checked(client.get(path+"/review",headers=header))
        assert current["tenant"]==tenant and current["subject"]==WITHDRAWER and current["sessions"]==1
        receipt=checked(client.post(path,json={"review":current["review"]},headers=header))
        assert validate_receipt(receipt,tenant,WITHDRAWER)==receipt
        assert checked(client.get(path+"/receipt",params={"review_id":current["review"]},headers=header))==receipt
        assert checked(client.post(path,json={"review":current["review"]},headers=header))==receipt
        with login.engine.connect() as db:
            assert db.scalar(select(sessions.c.fingerprint).where(
                sessions.c.fingerprint==fingerprint(pending))) is None
        assert login.resolve(tokens[tenant,WITHDRAWER]) is not None
        assert login.resolve(tokens[ACTIVE[1],"owner"]) is not None
        evidence[tenant,"withdrawal"]=receipt
    return evidence


def read_notice(client, root, tenant, token, expected, checked, auth):
    path=root+"/tenants/"+tenant+"/inbox"
    assert checked(client.get(path,headers=auth(token)))==expected


def read_withdrawal(client, root, tenant, token, expected, checked, auth):
    path=root+"/tenants/"+tenant+"/withdrawal"
    assert checked(client.get(path+"/receipt",headers=auth(token),
        params={"review_id":expected["review"]}))==expected
    result=checked(client.get(path,headers=auth(token)))
    assert result["receipt"]==expected and result["linked"] is False and result["can_withdraw"] is False
