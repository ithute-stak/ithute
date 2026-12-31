"""Bounded signed-in delivery receipt timing on synthetic encrypted archives."""

import argparse
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack
import json
from threading import Barrier
from secrets import token_urlsafe
from time import perf_counter, time
from uuid import uuid4, uuid5
from unittest.mock import patch

from cryptography.fernet import Fernet
from httpx import Client
from sqlalchemy.orm import sessionmaker

from ithute_business_documents import create_app, storage
from ithute_business_documents.service import BusinessDocuments
from ithute_document_engine.archive import Save
from ithute_document_engine.documents import Document
from ithute_shared.licensing import ProductLicenses, Subscription
from ithute_shared.login import ProductLogin, initialize

from .measure import summarize
from .measure_tenant_sessions import _loopback
from .rehearse import disposable, elapsed, snapshot

PRODUCT = "business_documents"
ROOT = "/api/v1/" + PRODUCT


def run(*, secured=False):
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
        rows, clients, tokens = [], [], []

        app = create_app(verify=login, service=service)
        ProductLicenses(PRODUCT, {"local": {PRODUCT: ["view"]}},
                        [Subscription(str(t), "local", "active", 0, int(time()) + 900) for t in tenants],
                        required={"documents.read": "view"}).install(app)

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
            login.provision(str(tenant), str(actor), name, ["documents.read"], password=password)
            token = login.local(str(tenant), name, password)["token"]
            tokens.append(token)

        before = snapshot(data)
        origin = stack.enter_context(_loopback(app))
        for token in tokens:
            clients.append(stack.enter_context(Client(
                base_url=origin, trust_env=False, follow_redirects=False,
                headers={"Authorization": "Bearer " + token}, timeout=15
            )))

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


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--security", action="store_true")
    run(secured=parser.parse_args().security)
