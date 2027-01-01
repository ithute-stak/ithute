"""Billing adapter for the existing named native migration acceptance.

All existing Billing workload and trial tests remain independent. The fixture
contains local draft invoices, unverified non-dispatched synthetic event
metadata, reviewed catalog proposals and local plan draft receipts. No provider,
real invoice finalization, payment, publication or subscription action occurs.
"""
from time import time
from uuid import UUID, uuid4

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import sessionmaker

from ithute_shared.licensing import ProductLicenses, Subscription

RIGHTS = ["billing.read", "billing.manage"]


def prohibit(*args, **kwargs):
    raise AssertionError("External action is prohibited")


def populate(source, tenants, actors):
    from ithute_billing import database, models
    from .billing_hardware_restore_workload import billing_seed
    history, _ = billing_seed(source, tenants, actors, [uuid4(),uuid4()])
    # This optional table is part of full native schema V1 even though the
    # separate real trial-receipt fixture owns populated start/cancel coverage.
    database.provision_trials(source)
    resources = []
    with sessionmaker(source)() as db:
        for tenant, proposals in zip(tenants, history, strict=True):
            invoice = db.scalars(select(models.BillingInvoice).where(
                models.BillingInvoice.tenant_id == tenant)).one()
            event = db.scalars(select(models.BillingPaymentEvent).where(
                models.BillingPaymentEvent.tenant_id == tenant)).one()
            resources.append(dict(invoice=str(invoice.id), event=str(event.id),
                                  proposals=proposals))
    return [[UUID(p["proposal_id"]) for p in lane] for lane in history], resources


def application(runtime, login, tenants, *, expired=False, seed=False):
    from ithute_billing import create_app
    from ithute_billing.usage import Usage

    def meter(tenant):
        assert seed and tenant in tenants
        return Usage(tenant=tenant, mailboxes=2, domains=1, allocated_storage_bytes=256,
            api_keys=0, hosted_projects=0, hosting_storage_bytes=0, hosting_database_count=0,
            hosting_database_storage_bytes=0, hosting_source_storage_bytes=0)

    app = create_app(verify=login, sessions=sessionmaker(runtime), meter=meter if seed else prohibit,
                     plan_drafts=True, catalog_proposals=True)
    ProductLicenses("billing", {"fixture":{"billing":["read","manage"]}}, [
        Subscription(str(t),"fixture","active",0,1 if expired else int(time())+1800)
        for t in tenants], required={"billing.read":"read","billing.manage":"manage"}).install(app)
    return app


def checked(response, status=200):
    assert response.status_code == status, (response.status_code, status)
    if status == 200:
        assert "no-store" in response.headers["cache-control"]
    return response.json()


def headers(token):
    return {"Authorization":"Bearer "+token}


def path(tenant):
    return f"/api/v1/billing/tenants/{tenant}"


def seed_drafts(source, login, tenants, tokens, resources):
    """Only the actual local manager route can establish its canonical receipt."""
    with TestClient(application(source,login,tenants,seed=True)) as client:
        for tenant, token, resource in zip(tenants,tokens,resources,strict=True):
            root = path(tenant)+"/plan-draft"
            h = headers(token)
            review = checked(client.get(root,headers=h))
            assert review["revision"] == 0 and review["meter_available"] is True
            option = next(row for row in review["items"] if row["code"]=="fixture")
            receipt = checked(client.post(root,headers=h,json={
                "revision":0,"plan_id":option["plan_id"],"review":option["review"]}))
            assert receipt == {"product":"billing","tenant_id":str(tenant),"revision":1,
                               "plan_id":option["plan_id"],"review":option["review"]}
            assert checked(client.get(root+"/status",headers=h)) == receipt
            resource["draft"] = receipt


def read_workflow(runtime, login, tenants, tokens, rows, resources, foreign, limited, *, expired):
    output = []
    with TestClient(application(runtime,login,tenants,expired=expired)) as client:
        for lane,(tenant,token,resource) in enumerate(zip(tenants,tokens,resources,strict=True)):
            root = path(tenant)
            h = headers(token)
            if expired:
                for endpoint in ("/catalog-proposals","/invoices","/payments","/plan-draft/status"):
                    checked(client.get(root+endpoint,headers=h),403)
                continue
            catalog = checked(client.get(root+"/catalog-proposals",headers=h))
            assert catalog["tenant_id"] == str(tenant)
            expected = list(reversed(resource["proposals"][-50:]))
            assert catalog["items"] == expected
            ident = str(rows[lane][-1])
            receipt = checked(client.get(root+"/catalog-proposals/receipt",headers=h,
                                         params={"proposal_id":ident}))
            assert receipt == resource["proposals"][-1]
            checked(client.get(root+"/catalog-proposals/receipt",headers=h,
                               params={"proposal_id":str(rows[1-lane][-1])}),404)
            invoice = checked(client.get(root+"/invoices",headers=h))["items"]
            assert len(invoice)==1 and invoice[0]["id"]==resource["invoice"]
            assert invoice[0]["tenant_id"]==str(tenant) and invoice[0]["status"]=="draft"
            event = checked(client.get(root+"/payments",headers=h))["items"]
            assert len(event)==1 and event[0]["id"]==resource["event"]
            assert event[0]["invoice_id"]==resource["invoice"] and event[0]["processed"] is False
            draft = checked(client.get(root+"/plan-draft/status",headers=h))
            assert draft==resource["draft"]
            for endpoint in ("/catalog-proposals","/invoices","/payments","/plan-draft/status"):
                for bad in (tokens[1-lane],foreign,limited):
                    assert client.get(root+endpoint,headers=headers(bad)).status_code in (401,403)
                assert client.get(root+endpoint).status_code in (401,403)
            output.append((catalog,receipt,invoice,event,draft))
    return output
