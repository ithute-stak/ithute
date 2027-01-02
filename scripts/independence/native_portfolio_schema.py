"""Synthetic control-plane fixture adapters for the shared native migration drill.

Only scoped read APIs and their local history validators execute. No provider,
placement, registrar, queue dispatcher, mailbox login or credential operation
can be called. All fixtures are new and exist only in the disposable cluster.
"""
from datetime import timedelta
from hashlib import sha256
from importlib import import_module
import json
from time import time
from types import SimpleNamespace
from uuid import UUID, uuid4

from fastapi import HTTPException
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import sessionmaker

from ithute_shared.licensing import ProductLicenses, Subscription

PRODUCTS = ("hosting", "domains", "mail_operations")
RIGHTS = {
    "hosting": ("hosting.read", "hosting.manage"),
    "domains": ("dns.read",),
    "mail_operations": ("mail.read",),
}


def prohibit(*args, **kwargs):
    raise AssertionError("Native schema rehearsal must not invoke any provider")


def name(lane):
    return f"native-{lane}.invalid"


def queue_id(index):
    return f"{index:05X}"


def populate(engine, product, m, tenants, actors, count, stamp):
    m.initialize(engine)
    rows = [[uuid4() for _ in range(count)] for _ in tenants]
    resources = [uuid4(), uuid4()]
    with engine.begin() as db:
        def insert(model, **values):
            db.execute(model.__table__.insert(), values)
        db.execute(m.Account.__table__.insert(), [{"tenant_id": t} for t in tenants])
        for lane, (tenant, actor, resource) in enumerate(zip(tenants, actors, resources, strict=True)):
            node, reviewer = uuid4(), uuid4()
            if product == "hosting":
                for i, key in enumerate(rows[lane]):
                    instant = stamp + timedelta(seconds=i)
                    insert(m.HostingProject, id=key, tenant_id=tenant, node_id=node,
                           domain_id=None, name=f"Fixture project {lane}-{i}", slug=f"native-{lane}-{i}",
                           hostname=None, runtime="static", storage_mb=512, memory_mb=256,
                           cpu_millicores=300, pid_limit=64, status="configured",
                           rules_version=m.HOSTING_RULES_VERSION, rules_accepted_at=instant,
                           rules_accepted_by_user_id=actor, created_by_user_id=actor,
                           created_at=instant, updated_at=instant)
                    insert(m.Audit, id=uuid4(), tenant_id=tenant, actor=actor,
                           action="hosting.project.create", resource="hosting_project",
                           resource_id=key, recorded_at=instant, details=json.dumps(dict(
                               node_id=str(node), runtime="static", storage_mb=512, memory_mb=256,
                               cpu_millicores=300, rules_version=m.HOSTING_RULES_VERSION), sort_keys=True))
                # A genuine compound project FK, but no provisioned service or credential.
                insert(m.HostingDatabase, id=resource, tenant_id=tenant, project_id=rows[lane][-1],
                       node_id=node, engine="postgresql", database_name=f"native_{lane}",
                       username=f"native_fixture_{lane}", encrypted_password="synthetic-opaque-fixture-only",
                       internal_port=5432, storage_mb=128, status="queued", operation="provision",
                       created_by_user_id=actor, created_at=stamp, updated_at=stamp)
                insert(m.Source, id=uuid4(), tenant_id=tenant, source_type="zip",
                       size_bytes=128+lane, status="ready")
            elif product == "domains":
                domain = name(lane)
                insert(m.Domain, id=resource, tenant_id=tenant, ascii_name=domain, unicode_name=domain,
                       status=m.DomainStatus.verified, dns_mode=m.DomainDnsMode.platform,
                       verification_token_hash=sha256(str(resource).encode()).hexdigest(),
                       verification_token_hint=str(resource)[:8],
                       verification_record_name="_fixture." + domain, ownership_verified_at=stamp,
                       created_by_user_id=actor, zone_revision=2, created_at=stamp, updated_at=stamp)
                insert(m.DomainVerificationAttempt, id=uuid4(), domain_id=resource,
                       actor_user_id=actor, success=True, created_at=stamp)
                insert(m.DomainEvent, id=uuid4(), domain_id=resource, tenant_id=tenant,
                       actor_user_id=actor, event_type="domain.verify", metadata_json='{"success": true}',
                       created_at=stamp)
                insert(m.Record, domain_id=resource, name="www", rtype="A", ttl=300,
                       contents=["192.0.2.10"])
                for i, key in enumerate(rows[lane]):
                    instant = stamp + timedelta(seconds=i)
                    insert(m.DomainOrder, id=key, tenant_id=tenant, domain_name=domain,
                           operation="renew", years=1, provider="manual", provider_order_id=None,
                           status="pending", response_json='{"registrar_automation": false}',
                           created_by_user_id=actor, created_at=instant)
                    insert(m.Audit, id=uuid4(), tenant_id=tenant, actor=actor, resource=key,
                           action="domain.order.create",
                           details={"operation":"renew","domain":domain,"years":1}, created_at=instant)
            else:
                domain_id = uuid4()
                insert(m.MailNode, id=node, tenant_id=tenant, hostname=f"node-{lane}.invalid",
                       role="fixture", status="offline", smtp_ready=False, imap_ready=False,
                       tls_ready=False, backup_ready=False)
                for i, key in enumerate(rows[lane]):
                    instant = stamp + timedelta(seconds=i)
                    address = f"mail-{i:05d}@{name(lane)}"
                    # Explicit inert hash marker, never a usable mailbox credential.
                    insert(m.Mailbox, id=key, tenant_id=tenant, domain_id=domain_id,
                           local_part=f"mail-{i:05d}", address=address, display_name=f"Fixture {i}",
                           password_hash="!synthetic-disabled-hash", quota_bytes=100*1024**2,
                           storage_type=m.MailboxStorageType.internal, mail_node_id=node,
                           status=m.MailboxStatus.active, created_by_user_id=actor,
                           password_changed_at=instant, created_at=instant, updated_at=instant)
                    insert(m.PendingSync, mailbox_id=key, revision=1, status="pending")
                    action = "delete" if i % 2 else "retry"
                    insert(m.QueueReview, tenant_id=tenant, snapshot_id=resource, queue_id=queue_id(i),
                           action=action, actor=actor, created_at=instant)
                    insert(m.Audit, id=uuid4(), tenant_id=tenant, actor=actor,
                           action="queue.review."+action, resource=queue_id(i), created_at=instant)
                    if i % 2:
                        insert(m.Audit, id=uuid4(), tenant_id=tenant, actor=reviewer,
                               action="queue.rejected", resource=f"{resource}/{queue_id(i)}/{action}",
                               created_at=instant+timedelta(seconds=1))
                insert(m.MailAlias, id=uuid4(), tenant_id=tenant, domain_id=domain_id,
                       source_address=f"alias@{name(lane)}", destination_address=f"mail-00000@{name(lane)}",
                       active=True, created_by_user_id=actor, created_at=stamp)
                group = uuid4()
                insert(m.DistributionGroup, id=group, tenant_id=tenant, domain_id=domain_id,
                       local_part="group", address=f"group@{name(lane)}",
                       active=True, created_by_user_id=actor, created_at=stamp)
                insert(m.DistributionGroupMember, id=uuid4(), group_id=group,
                       destination_address=f"mail-00000@{name(lane)}", created_at=stamp)
        # Negative native dependency/duplicate checks are real savepoint
        # failures. They neither change the accepted fixture nor hide unrelated
        # constraint failures. Retained rows are compared at every migration gate.
        def rejects(model, expected, **values):
            try:
                with db.begin_nested():
                    insert(model, **values)
            except IntegrityError as error:
                assert getattr(error.orig, "sqlstate", None) == expected
            else:
                raise AssertionError("Native dependency or duplicate was accepted")

        if product == "hosting":
            extra = dict(id=uuid4(), tenant_id=tenants[0], project_id=rows[1][-1],
                         engine="postgresql", database_name="invalid_foreign_project",
                         username="invalid_foreign_project", encrypted_password="inert-fixture",
                         internal_port=5432, storage_mb=128, status="queued", operation="provision",
                         created_by_user_id=actors[0], created_at=stamp, updated_at=stamp)
            rejects(m.HostingDatabase, "23503", **extra)
            extra.update(id=uuid4(), project_id=rows[0][-1], database_name="native_0",
                         username="native_fixture_0")
            rejects(m.HostingDatabase, "23505", **extra)
        elif product == "domains":
            record = dict(name="www",rtype="A",ttl=300,contents=["192.0.2.10"])
            rejects(m.Record,"23503",domain_id=uuid4(),**record)
            rejects(m.Record,"23505",domain_id=resources[0],**record)
        else:
            rejects(m.PendingSync,"23503",mailbox_id=uuid4(),revision=1,status="pending")
            rejects(m.PendingSync,"23505",mailbox_id=rows[0][0],revision=1,status="pending")
    return rows, resources


def service(product, runtime):
    mod = import_module("ithute_"+product+".service")
    sessions = sessionmaker(runtime)
    if product == "hosting":
        return mod.Hosting(sessions, prohibit, prohibit, prohibit, prohibit)
    if product == "domains":
        return mod.Domains(sessions, prohibit, prohibit, "unused.invalid", certificate=prohibit)
    return mod.Operations(sessions, prohibit, prohibit, prohibit, "unused.invalid", "unused.invalid",
                          queue=prohibit, signing_key=prohibit)


def read_workflow(product, runtime, login, tenants, tokens, rows, resources, foreign, limited, *, expired):
    module = import_module("ithute_"+product)
    m = import_module("ithute_"+product+".storage")
    app = module.create_app(verify=login, service=service(product, runtime))
    ProductLicenses(product, {"fixture": {product: ["read"]}}, [
        Subscription(str(tenant), "fixture", "active", 0, 1 if expired else int(time())+1800)
        for tenant in tenants], required={right:"read" for right in RIGHTS[product]}).install(app)

    def header(token):
        return {"Authorization":"Bearer "+token}

    def read(client, path, token, *, params=None, status=200):
        response = client.get(path, params=params, headers=header(token))
        assert response.status_code == status, (product, path.split("/")[-1], response.status_code, status)
        if status == 200:
            assert "no-store" in response.headers["cache-control"]
            return response.json()

    output = []
    with TestClient(app) as client:
        for lane, tenant in enumerate(tenants):
            root = f"/api/v1/{product}/tenants/{tenant}"
            collection = {"hosting":"/projects","domains":"/orders","mail_operations":"/mailboxes"}[product]
            path = root+collection
            if expired:
                read(client, path, tokens[lane], status=403)
                continue
            token = tokens[lane]
            value = read(client, path, token)
            entries = value["items"] if product == "hosting" else value
            ids = [item["id"] for item in entries]
            assert len(ids) == len(rows[lane]) and len(set(ids)) == len(ids)
            assert all(item["tenant_id"] == str(tenant) for item in entries)
            assert set(ids) == set(map(str, rows[lane]))
            # Only assert order for endpoints that actually promise it.
            if product == "hosting":
                assert ids == list(map(str,reversed(rows[lane])))
            elif product == "mail_operations":
                assert ids == list(map(str,rows[lane]))
            else:
                entries = sorted(entries,key=lambda item:item["id"])
            output.append(entries)
            for bad in (tokens[1-lane], foreign, limited):
                response = client.get(path, headers=header(bad))
                assert response.status_code in (401,403)
            assert client.get(path).status_code in (401,403)

            if product == "hosting":
                db_rows = read(client, root+"/databases",token)["items"]
                assert len(db_rows) == 1 and db_rows[0]["id"] == str(resources[lane])
                assert db_rows[0]["project_id"] == str(rows[lane][-1])
                assert "encrypted_password" not in db_rows[0]
                review = read(client, root+"/projects/status-review",token,
                              params={"project_id":str(rows[lane][-1]),"target_status":"suspended"})
                assert UUID(review.pop("request_id")).version == 4
                assert review["project_id"] == str(rows[lane][-1]) and review["history_count"] == 1
                assert (review["status"],review["target_status"]) == ("configured","suspended")
                read(client, root+"/projects/status-review",token,
                     params={"project_id":str(rows[1-lane][-1]),"target_status":"suspended"},status=404)
                output.extend((db_rows,review))
            elif product == "domains":
                claim = read(client, root+f"/claims/{resources[lane]}",token)
                zone = read(client, root+f"/claims/{resources[lane]}/zone",token)
                assert claim["name"] == name(lane) and claim["revision"] == zone["revision"] == 2
                assert zone["published"] is False and zone["rrsets"] == [
                    {"name":"www","type":"A","ttl":300,"records":[{"content":"192.0.2.10","disabled":False}]}]
                review = read(client,root+"/order-review",token,params={"name":name(lane)})
                assert review["total"] == len(rows[lane])
                assert [x["id"] for x in review["items"]] == list(map(str,reversed(rows[lane][-8:])))
                assert review["draft"] == {"revision":2,"published":False,"count":1}
                hidden = read(client,root+"/order-review",token,params={"name":name(1-lane)})
                assert hidden["total"] == 0 and hidden["claim"] is None and hidden["items"] == []
                read(client,root+f"/claims/{resources[1-lane]}",token,status=404)
                # Actual product-local, no-write historical validator, used by
                # the receipt route. This role intentionally cannot lock accounts.
                validator = import_module("ithute_domains.service").request_receipt
                with sessionmaker(runtime)() as db:
                    actor = UUID(login.resolve(token).subject)
                    assert all(item["created_by_user_id"] == str(actor) for item in entries)
                    intent = SimpleNamespace(order_id=rows[lane][-1],domain_name=name(lane),
                                             operation="renew",years=1)
                    receipt = validator(db,tenant,SimpleNamespace(id=actor),intent)
                    assert receipt["status"] == "pending" and receipt["dispatch_attempted"] is False
                    assert receipt["order_id"] == rows[lane][-1]
                    try:
                        validator(db,tenants[1-lane],SimpleNamespace(id=actor),intent)
                    except HTTPException as e:
                        assert e.status_code == 404
                    else:
                        raise AssertionError("Foreign order receipt exposed")
                output.extend((claim,zone,review,receipt))
            else:
                mailbox = read(client,root+f"/mailboxes/{rows[lane][-1]}",token)
                assert mailbox == entries[-1] and mailbox["sync"] == "pending"
                assert not {"password_hash","storage_path"} & mailbox.keys()
                read(client,root+f"/mailboxes/{rows[1-lane][-1]}",token,status=404)
                # Same exact native audit reconciler as the historical queue
                # receipt route, with no account write lock or queue adapter.
                states = import_module("ithute_mail_operations.review_history").checked_states
                with sessionmaker(runtime)() as db:
                    requests = list(db.scalars(select(m.QueueReview).where(
                        m.QueueReview.tenant_id==tenant,m.QueueReview.snapshot_id==resources[lane])
                        .order_by(m.QueueReview.queue_id)))
                    assert [r.queue_id for r in requests] == [queue_id(i) for i in range(len(rows[lane]))]
                    subject = login.resolve(token).subject
                    assert all(str(r.actor)==subject for r in requests)
                    state = states(db,tenant,resources[lane],requests)
                    assert state == {queue_id(i):"rejected" if i%2 else "pending"
                                     for i in range(len(rows[lane]))}
                    assert not list(db.scalars(select(m.QueueReview).where(
                        m.QueueReview.tenant_id==tenant,m.QueueReview.snapshot_id==resources[1-lane])))
                output.extend((mailbox,state))
    return output


def explain_parameters(product, row, stamp, count):
    """Typed representative restrictions for the exact native index query shapes."""
    if product == "hosting":
        return {"resource":("resource=:kind","hosting_project"),
                "resource_id":("resource_id=:key",row),
                "project_id":("project_id=:key",row),
                "action":("action=:action","hosting.project.create")}
    if product == "domains":
        return {"domain_name":("domain_name=:name",name(0)),
                "resource":("resource=:key",row),
                "action":("action=:action","domain.order.create")}
    return {"queue_id":("queue_id=:queue",queue_id(count-1)),
            "created_at":("created_at=:instant",stamp+timedelta(seconds=count-1)),
            "resource":("resource=:queue",queue_id(count-1)),
            "action":("action=:action","queue.review.delete" if (count-1)%2 else "queue.review.retry")}
