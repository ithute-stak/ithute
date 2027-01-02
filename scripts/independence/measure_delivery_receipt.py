"""Bounded signed-in delivery receipt timing on synthetic encrypted archives."""

import argparse
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack
import json
from threading import Barrier
from secrets import token_urlsafe
from time import perf_counter, time
from uuid import UUID, uuid4, uuid5
from unittest.mock import patch

from cryptography.fernet import Fernet
from fastapi.responses import JSONResponse
from httpx import Client
from sqlalchemy.orm import sessionmaker

from ithute_business_documents import create_app, storage
from ithute_business_documents.service import BusinessDocuments
from ithute_document_engine.archive import Save
from ithute_document_engine.documents import Document, KINDS
from ithute_shared.licensing import ProductLicenses, Subscription
from ithute_shared.login import ProductLogin, initialize

from .measure import summarize
from .measure_tenant_sessions import _loopback
from .rehearse import disposable, elapsed, snapshot
from .reviewed_workload import (
    ROUNDS, additions, evidence, measure_batches, reader_indices, rounds, unchanged_except,
)

PRODUCT = "business_documents"
ROOT = "/api/v1/" + PRODUCT


def reviewed_delivery(data, origin, tenants, rows, login, credentials, cipher, lost_replies,
                      *, secured, reverse, restored_sessions=None, retained_archives=512,
                      report_context=None):
    """Save first notes during independent owner reads; reconcile encrypted state."""
    before = snapshot(data)
    receipts = [{}, {}]
    order = rounds(reverse)
    with ExitStack() as stack:
        clients, tokens = [], []
        for lane, (name, password) in enumerate(credentials):
            token = (login.local(str(tenants[lane % 2]), name, password)["token"]
                     if restored_sessions is None else restored_sessions[0][lane])
            tokens.append(token)
            clients.append(stack.enter_context(Client(
                base_url=origin, trust_env=False, follow_redirects=False,
                headers={"Authorization": "Bearer " + token}, timeout=15,
            )))

        # Each writer also gets a separate signed-in session for same-owner
        # reads. Independent owner readers keep tenant/owner isolation in the
        # workload; same-owner reads contend with the exclusive first save.
        same_owner_clients, same_owner_tokens = [], []
        for lane, (name, password) in enumerate(credentials[:2]):
            token = (login.local(str(tenants[lane]), name, password)["token"]
                     if restored_sessions is None else restored_sessions[1][lane])
            assert token not in tokens and token not in same_owner_tokens
            same_owner_tokens.append(token)
            same_owner_clients.append(stack.enter_context(Client(
                base_url=origin, trust_env=False, follow_redirects=False,
                headers={"Authorization": "Bearer " + token}, timeout=15,
            )))

        def url(lane):
            return f"{ROOT}/tenants/{tenants[lane % 2]}/delivery-notes"

        def compare(lane, original, *, client=None):
            client = clients[lane] if client is None else client
            response = client.get(url(lane) + "/receipt",
                                         params={"request_id": original["request_id"]})
            assert response.status_code == 200 and "no-store" in response.headers["cache-control"]
            assert response.json() == original

        for lane in range(2):
            assert clients[lane + 2].get(url(lane)).status_code == 403
            assert clients[lane].get(url(1 - lane)).status_code == 403
            assert clients[lane + 2].get(url(lane) + "/receipt",
                params={"request_id": rows[lane][0]["request_id"]}).status_code == 404
            compare(lane + 2, rows[lane + 2][0])
        assert before == snapshot(data)

        def write(lane, index):
            original = rows[lane][0]
            start = perf_counter()
            prepared = clients[lane].get(url(lane))
            assert prepared.status_code == 200
            ids = prepared.json()
            assert set(ids) == {"tenant_id", "owner_id", "request_id"}
            assert ids["tenant_id"] == original["tenant_id"] and ids["owner_id"] == original["owner_id"]
            assert UUID(ids["request_id"]).version == 4
            fields = dict(company="Synthetic", party=f"Mixed tenant {lane}",
                          detail=f"Mixed delivery {index}", issued="2026-12-30",
                          items=[dict(description=f"Parcel {index}", quantity=index + 1)])
            payload = dict(ids, **fields)
            # Lost response only after the real successful commit; compare
            # the read-only receipt without issuing another create request.
            saved = clients[lane].post(url(lane), json=payload,
                                      headers={"X-Ithute-Synthetic-Lost-Reply": "1"})
            assert saved.status_code == 503 and saved.json() == {"detail": "Synthetic lost reply"}
            key = str(uuid5(UUID(ids["owner_id"]), "delivery:" + UUID(ids["request_id"]).hex))
            expected = dict(payload, id=key, revision=1,
                            reference=f"DLV-2026-{(129 if restored_sessions is None else 130) + order.index(index):06d}")
            compare(lane, expected)
            duration = elapsed(start)
            receipts[lane][index] = expected
            # The original payload can be replayed without allocating a
            # number; a conflicting payload and an alternate owner cannot.
            replayed = clients[lane].post(url(lane), json=payload)
            assert replayed.status_code == 200
            assert replayed.json() == {k: expected[k] for k in
                ("tenant_id", "owner_id", "request_id", "id", "revision", "reference")}
            conflict = clients[lane].post(url(lane), json=dict(payload, detail="Conflicting detail"))
            assert conflict.status_code == 409
            return duration

        def read(lane, index):
            samples = []
            indices = reader_indices(index, lane, len(rows[lane + 2]))
            for offset, n in enumerate(indices):
                start = perf_counter()
                if offset < len(indices) // 2:
                    compare(lane, rows[lane][n], client=same_owner_clients[lane])
                else:
                    compare(lane + 2, rows[lane + 2][n])
                samples.append(elapsed(start))
            return samples

        writes, reads = measure_batches(write, read, reverse=reverse)
        for lane in range(2):
            for receipt in receipts[lane].values():
                ids = {k: receipt[k] for k in ("tenant_id", "owner_id", "request_id",
                           "company", "party", "detail", "issued", "items")}
                assert clients[lane + 2].post(url(lane), json=ids).status_code == 403
                assert clients[lane + 2].get(url(lane) + "/receipt",
                    params={"request_id": receipt["request_id"]}).status_code == 404
        # Selective session logout leaves the other owner session valid,
        # then revoke it too. No access survives final teardown.
        if restored_sessions is not None:
            restored_sessions[2]()
        for lane, token in enumerate(same_owner_tokens):
            reader = same_owner_clients[lane]
            if restored_sessions is None:
                assert reader.post(ROOT + "/auth/logout").status_code == 200
            assert login.resolve(token) is None
            assert reader.get(url(lane) + "/receipt",
                params={"request_id": rows[lane][0]["request_id"]}).status_code == 401
            compare(lane, rows[lane][0])
        if restored_sessions is not None:
            auth_events = restored_sessions[3]()
        for lane, token in enumerate(tokens):
            if restored_sessions is None:
                assert clients[lane].post(ROOT + "/auth/logout").status_code == 200
            assert login.resolve(token) is None
            assert clients[lane].get(url(lane) + "/receipt",
                params={"request_id": rows[lane][0]["request_id"]}).status_code == 401

    assert len(lost_replies) == 2 * ROUNDS and set(lost_replies) == {200}
    after = snapshot(data)
    assert after.keys() == before.keys()
    archived = ("business_documents", "imail_archive")
    series = ("business_documents", "imail_series")
    activity = ("business_documents", "imail_activity")
    expected = {receipt["id"]: receipt for lane in receipts for receipt in lane.values()}
    assert len(expected) == 2 * ROUNDS

    new_records = additions(before, after, archived, len(expected))
    assert len(before[archived]) == retained_archives
    assert {row["id"] for row in new_records} == set(expected)
    decrypt = lambda ciphertext: cipher.decrypt(ciphertext.encode()).decode()
    for row in new_records:
        receipt = expected[row["id"]]
        assert row["mailbox_id"] == receipt["owner_id"] and row["revision"] == 1
        assert row["category"] == "document"
        document = Document(kind="delivery", reference=receipt["reference"],
                           **{k: receipt[k] for k in ("company", "party", "issued", "detail", "items")})
        assert Document.model_validate_json(decrypt(row["payload"])) == document
        assert decrypt(row["caption"]) == f"{KINDS['delivery'][0]} {document.reference} · {document.party}"
    events = additions(before, after, activity, len(expected))
    assert {(e["mailbox_id"], json.dumps(json.loads(decrypt(e["event"])), sort_keys=True))
            for e in events} == {
        (r["owner_id"], json.dumps(dict(action="Saved document", document=key,
                                     revision=1, actor=r["owner_id"]), sort_keys=True))
        for key, r in expected.items()
    }
    writers = {rows[lane][0]["owner_id"] for lane in range(2)}
    prior_counters = {(r["mailbox_id"], r["series"]): r["number"] for r in map(json.loads, before[series])}
    next_counters = {(r["mailbox_id"], r["series"]): r["number"] for r in map(json.loads, after[series])}
    assert len(prior_counters) == len(next_counters)
    if restored_sessions is None:
        assert len(prior_counters) == 4
        updated_series = {key for key in prior_counters if key[0] in writers}
    else:
        # The complete composite source also contains unrelated invoice and
        # quotation counters. Only the delivery series of the two writers
        # may change; names are determined by actual document kind/year.
        updated_series = {key for key in prior_counters if key[0] in writers
                          and key[1] == "DLV-2026"}
        assert len(updated_series) == 2
    assert next_counters == {key: number + (ROUNDS if key in updated_series else 0)
                            for key, number in prior_counters.items()}
    unchanged_except(before, after, {archived, series, activity})
    report = evidence(writes, reads, reverse=reverse, secured=secured)
    report.update(product=PRODUCT, records=512, tenants=2, owners=4, audited_writes=len(events),
                  preserved_ciphertext_rows=512, committed_lost_replies=len(lost_replies),
                  exact_replays=len(expected), conflicting_replays=len(expected),
                  same_owner_reads=len(reads) // 2, independent_owner_reads=len(reads) // 2,
                  reconciled_series=len(next_counters))
    if restored_sessions is not None:
        from .documents_composite_delta import reconcile
        expected_models = [dict(receipt, expected_document=Document(
            kind="delivery", reference=receipt["reference"],
            **{k: receipt[k] for k in ("company", "party", "issued", "detail", "items")}
        ).model_dump(mode="json")) for receipt in expected.values()]
        assert reconcile(before, after, expected_models, decrypt) == len(expected)
        report.update(report_context or {}, reconciled_security_events=auth_events,
                      preserved_ciphertext_rows=retained_archives)
    print(json.dumps(report), flush=True)
    assert report["within_bounds"], "Reviewed Business Documents latency or Python RSS exceeded the declared bound"


def run(*, secured=False, reviewed=False, reverse=False, reviewed_only=False):
    if not __debug__:
        raise RuntimeError("Assertions required")
    with disposable() as (fresh, _), ExitStack() as stack:
        data, auth = fresh("receipt_timing_data"), fresh("receipt_timing_auth")
        stack.callback(data.dispose)
        stack.callback(auth.dispose)
        storage.initialize(data)
        initialize(auth, PRODUCT)
        policy = None
        if secured:
            from ithute_shared.security import ProductSecurity, initialize as controls
            controls(auth, PRODUCT)
            policy = ProductSecurity(PRODUCT, auth)
        login = ProductLogin(PRODUCT, auth, security=policy)
        cipher = Fernet(Fernet.generate_key())
        stack.enter_context(patch("ithute_document_engine.documents.httpx.post",
                                  side_effect=AssertionError("External provider not allowed")))
        service = BusinessDocuments(sessions=sessionmaker(data),
                                    encrypt=lambda v: cipher.encrypt(v.encode()).decode(),
                                    decrypt=lambda v: cipher.decrypt(v.encode()).decode(),
                                    digest=None, worker_url="http://unused.invalid")
        tenants = [uuid4(), uuid4()]
        rows, clients, tokens, credentials, lost_replies = [], [], [], [], []

        app = create_app(verify=login, service=service)
        ProductLicenses(PRODUCT, {"local": {PRODUCT: ["view"]}},
                        [Subscription(str(t), "local", "active", 0, int(time()) + 900) for t in tenants],
                        required={"documents.read": "view", "documents.write": "view"}).install(app)

        if reviewed:
            @app.middleware("http")
            async def lose_fixture_reply(request, call_next):
                response = await call_next(request)
                if (request.method == "POST" and request.url.path.endswith("/delivery-notes")
                        and request.headers.get("X-Ithute-Synthetic-Lost-Reply") == "1"
                        and response.status_code == 200):
                    lost_replies.append(response.status_code)
                    return JSONResponse({"detail": "Synthetic lost reply"}, 503)
                return response

        for lane in range(4):
            tenant, owner, actor = tenants[lane % 2], uuid4(), uuid4()
            with data.begin() as db:
                db.execute(storage.Owner.__table__.insert(), dict(
                    tenant_id=tenant, id=owner, subject=str(actor),
                    address=f"{actor}@example.invalid", status="active"
                ))
            records = []
            with service.sessions() as db:
                for index in range(128):
                    req = uuid4()
                    fields = dict(company="Synthetic", party=f"Fixture {lane}",
                                  detail=f"Warehouse {index}", issued="2026-12-30",
                                  items=[dict(description="Parcel", quantity=index + 1)])
                    doc = Document(kind="delivery", **fields)
                    doc.reference = service.store.next_reference(db, owner, doc)
                    key = uuid5(owner, "delivery:" + req.hex)
                    service.store.save(db, owner, Save(data=doc), create_id=key)
                    records.append(dict(**fields, tenant_id=str(tenant), owner_id=str(owner),
                                        request_id=str(req), id=str(key), revision=1, reference=doc.reference))
            rows.append(records)
            name, password = f"reader{lane}", token_urlsafe(24)
            rights = ["documents.read", "documents.write"] if reviewed and lane < 2 else ["documents.read"]
            login.provision(str(tenant), str(actor), name, rights, password=password)
            credentials.append((name, password))
            token = login.local(str(tenant), name, password)["token"]
            tokens.append(token)

        before = snapshot(data)
        origin = stack.enter_context(_loopback(app))
        for token in tokens:
            clients.append(stack.enter_context(Client(
                base_url=origin, trust_env=False, follow_redirects=False,
                headers={"Authorization": "Bearer " + token}, timeout=15
            )))

        if reviewed_only:
            # The forward invocation runs the original, complete read-only
            # suite. The reverse invocation isolates the mixed workload.
            for lane, token in enumerate(tokens):
                assert clients[lane].post(ROOT + "/auth/logout").status_code == 200
                assert login.resolve(token) is None
            assert before == snapshot(data)
            reviewed_delivery(data, origin, tenants, rows, login, credentials, cipher, lost_replies,
                              secured=secured, reverse=reverse)
            return

        def endpoint(tenant):
            return f"{ROOT}/tenants/{tenant}/delivery-notes/receipt"

        def read(lane, index):
            expected = rows[lane][index]
            start = perf_counter()
            result = clients[lane].get(endpoint(expected["tenant_id"]), params={"request_id": expected["request_id"]})
            duration = elapsed(start)
            assert result.status_code == 200 and "no-store" in result.headers["cache-control"]
            assert result.json() == expected
            return duration

        for lane in range(4):
            own = rows[lane][127]
            same_tenant = rows[(lane + 2) % 4][127]
            other_tenant = rows[(lane + 1) % 4][127]
            assert clients[lane].get(endpoint(own["tenant_id"]), params={"request_id": same_tenant["request_id"]}).status_code == 404
            assert clients[lane].get(endpoint(other_tenant["tenant_id"]), params={"request_id": other_tenant["request_id"]}).status_code == 403
            read(lane, 127)
        serial = [read(0, index) for index in range(100)]
        gate = Barrier(4, timeout=15)

        def batch(lane):
            gate.wait()
            return [read(lane, (lane * 17 + index * 53) % 128) for index in range(100)]

        with ThreadPoolExecutor(max_workers=4) as pool:
            samples = [value for group in pool.map(batch, range(4)) for value in group]
        assert len(samples) == 400
        for lane, token in enumerate(tokens):
            assert clients[lane].post(ROOT + "/auth/logout").status_code == 200
            assert login.resolve(token) is None
            expected = rows[lane][127]
            assert clients[lane].get(endpoint(expected["tenant_id"]), params={"request_id": expected["request_id"]}).status_code == 401
        assert before == snapshot(data)
        print(json.dumps(dict(records=512, tenants=2, owners=4, clients=4, security=secured,
                              serial=summarize(serial), parallel=summarize(samples),
                              over_two_seconds=sum(value > 2000 for value in serial + samples))))
        if reviewed:
            reviewed_delivery(data, origin, tenants, rows, login, credentials, cipher, lost_replies,
                              secured=secured, reverse=reverse)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--security", action="store_true")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--reviewed", action="store_true", help="Standard read suite and mixed reviewed workload")
    mode.add_argument("--reviewed-only", action="store_true", help="Mixed reviewed workload only; run the standard read suite separately")
    parser.add_argument("--reverse", action="store_true", help="Reverse the mixed workload's record order")
    args = parser.parse_args()
    if args.reverse and not (args.reviewed or args.reviewed_only):
        parser.error("--reverse requires a mixed workload")
    run(secured=args.security, reviewed=args.reviewed or args.reviewed_only,
        reverse=args.reverse, reviewed_only=args.reviewed_only)
