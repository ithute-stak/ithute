"""Use an empty, disposable loopback database named documents_tmp."""

from base64 import b64decode
from unittest.mock import patch
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
import os
import time

from fastapi.testclient import TestClient
from ithute_shared import ProductSession
from ithute_business_documents import create_app
from uuid import uuid4

from sqlalchemy import create_engine, select, delete, inspect
from sqlalchemy.exc import IntegrityError, ProgrammingError
from sqlalchemy.orm import sessionmaker
from ithute_business_documents.storage import initialize, Owner, tables
from ithute_business_documents.service import BusinessDocuments
from ithute_document_engine.documents import Document
from ithute_document_engine.archive import Save


def run():
    port = int(os.environ["PGPORT"])
    engine = create_engine(
        f"postgresql+psycopg://postgres@127.0.0.1:{port}/documents_tmp"
    )
    sessions = sessionmaker(engine)
    initialize(engine)
    service = BusinessDocuments(
        sessions=sessions,
        encrypt=lambda s: s[::-1],
        decrypt=lambda s: s[::-1],
        digest=lambda s: s,
        worker_url="http://unused.invalid",
    )
    store = service.store
    tenant = uuid4()
    owner = uuid4()
    with sessions.begin() as db:
        db.add(
            Owner(
                id=owner,
                subject="sample",
                tenant_id=tenant,
                address="test@example.invalid",
                status="active",
            )
        )
    barrier = Barrier(4)

    def create(index):
        doc = Document(
            kind="delivery",
            company="Test",
            party="Synthetic",
            issued="2026-12-01",
            detail="Example",
            items=[dict(description="Parcel", quantity=index + 1)],
        )
        with sessions.begin() as db:
            barrier.wait(timeout=15)
            doc.reference = store.next_reference(db, owner, doc)
            store.save(db, owner, Save(data=doc), commit=False)
            return doc.reference

    with ThreadPoolExecutor(4) as pool:
        assert len(set(pool.map(create, range(4)))) == 4
    try:
        initialize(engine)
    except ProgrammingError as exc:
        assert exc.orig.sqlstate == "42P06"
    else:
        raise AssertionError("Second provisioning should fail")
    archive = tables[0]
    fk, = [
        key for key in inspect(engine).get_foreign_keys(archive.name, schema=archive.schema)
        if key["constrained_columns"] == ["mailbox_id"]
    ]
    assert fk["referred_schema"] == "business_documents"
    assert fk["referred_table"] == "mailboxes" and fk["referred_columns"] == ["id"]
    assert fk["options"]["ondelete"] == "RESTRICT"
    with sessions() as db:
        prior = set(db.scalars(select(archive.c.id).where(archive.c.mailbox_id == owner)))
        assert len(prior) == 4
    try:
        with sessions.begin() as db:
            db.execute(delete(Owner).where(Owner.id == owner))
    except IntegrityError as exc:
        # PostgreSQL can report the FK violation or the more specific RESTRICT
        # violation. Neither is sufficient without the exact archive constraint.
        assert exc.orig.sqlstate in {"23503", "23001"}
        assert exc.orig.diag.constraint_name == fk["name"]
    else:
        raise AssertionError("Owner removal must not erase document history")
    with sessions() as db:
        ids = list(db.scalars(select(tables[0].c.id)))
        assert len(ids) == 4 and set(ids) == prior
        assert db.get(Owner, owner).tenant_id == tenant
        assert all(store.read(db, owner, key)["revision"] == 1 for key in ids)

    async def verify(token):
        if token not in {"writer", "reader", "other"}:
            return None
        permissions = {"documents.read"}
        if token != "reader":
            permissions.add("documents.write")
        return ProductSession(
            "business_documents",
            "other" if token == "other" else "sample",
            str(tenant),
            frozenset(permissions),
            int(time.time()) + 120,
        )

    with TestClient(create_app(verify=verify, service=service)) as client:
        base = f"/api/v1/business_documents/tenants/{tenant}"
        change = {"id": str(ids[0]), "revision": 1, "detail": "Updated destination"}
        headers = {"Authorization": "Bearer writer"}
        url = f"{base}/documents/{ids[0]}"
        listing = client.get(base + "/documents?offset=0", headers=headers).json()
        assert len(listing["items"]) == 4 and not listing["more"]
        opened = client.get(url, headers=headers).json()
        assert opened["tracked"] is False and opened["id"] == change["id"]
        original = opened["data"]

        def edit(token="writer", payload=change, path=base):
            return client.post(
                path + "/delivery-detail",
                json=payload,
                headers={"Authorization": "Bearer " + token},
            )

        assert edit("unknown").status_code == 401
        assert edit("reader").status_code == 403
        assert edit("other").status_code == 403
        assert edit(path=base.replace(str(tenant), str(uuid4()))).status_code == 403
        assert edit(payload={**change, "party": "Ignored"}).status_code == 422
        assert edit(payload={**change, "detail": " "}).status_code == 422
        assert edit().json() == {"id": change["id"], "revision": 2}
        assert edit().status_code == 409
        after = client.get(url, headers=headers).json()
        assert after["revision"] == 2
        assert after["data"] == {**original, "detail": change["detail"]}
        assert edit(payload={**change, "revision": 2}).json()["revision"] == 2
        with patch("httpx.post", side_effect=AssertionError("Provider not expected")):
            preview = client.get(url + "/pdf", headers=headers)
        assert preview.status_code == 200
        pdf = b64decode(preview.json()["pdf_base64"], validate=True)
        assert pdf.startswith(b"%PDF-") and pdf.rstrip().endswith(b"%%EOF")
        assert (
            client.get(
                url + "/pdf", headers={"Authorization": "Bearer other"}
            ).status_code
            == 403
        )
        with patch.object(
            store,
            "read",
            return_value={
                "data": Document.model_validate(original).model_copy(
                    update={"kind": "quotation"}
                ),
                "revision": 2,
                "tracked": False,
            },
        ), patch.object(store, "save", side_effect=AssertionError("Unexpected write")):
            assert edit(payload={**change, "revision": 2}).status_code == 409
        # Two editors opened the same untracked quotation. Only one may advance it.
        with patch("httpx.post") as worker:
            worker.return_value.json.return_value = dict(
                gross="25.00", deductions="0.00", tax="0.00", total="25.00"
            )
            data = dict(
                kind="quotation",
                company="Synthetic",
                party="Fixture",
                reference="QTN-01",
                issued="2026-12-10",
                detail="2026-12-20",
                items=[dict(description="Test", price="12.50", quantity=2)],
            )
            new = client.post(base + "/documents", headers=headers, json={"data": data})
            assert new.status_code == 200, new.text
            endpoint = base + "/document-detail"
            quote_url = base + "/documents/" + new.json()["id"]
            before = client.get(quote_url, headers=headers).json()
            request = dict(
                **new.json(),
                kind="quotation",
                reference="QTN-01",
                previous=data["detail"],
            )
            denied = client.post(
                endpoint,
                headers={"Authorization": "Bearer other"},
                json={**request, "detail": "2027-01-08"},
            )
            assert denied.status_code == 403
            ready = Barrier(2)

            def edit_quote(n):
                ready.wait(timeout=15)
                return client.post(
                    endpoint,
                    headers=headers,
                    json={**request, "detail": f"2027-01-0{n}"},
                )

            with ThreadPoolExecutor(max_workers=2) as pool:
                results = list(pool.map(edit_quote, (1, 2)))
            assert sorted(r.status_code for r in results) == [200, 409]
            winner = next(r.json() for r in results if r.status_code == 200)
            after = client.get(quote_url, headers=headers).json()
            assert winner["revision"] == after["revision"] == 2
            assert winner["detail"] in ("2027-01-01", "2027-01-02")
            assert after["data"] == {**before["data"], "detail": winner["detail"]}
        endpoint = base + "/delivery-notes"
        request = client.get(endpoint, headers=headers).json() | dict(
            company="Fixture",
            party="Recipient",
            detail="Warehouse",
            issued="2027-01-01",
            items=[dict(description="Parcel", quantity=2)],
        )
        gate = Barrier(4)

        def confirm(_):
            gate.wait(timeout=15)
            return client.post(endpoint, headers=headers, json=request)

        with ThreadPoolExecutor(4) as workers:
            responses = list(workers.map(confirm, range(4)))
        receipt = responses[0].json()
        assert all(r.status_code == 200 and r.json() == receipt for r in responses)
        assert receipt["reference"] == "DLV-2027-000001"
        assert (
            client.post(
                endpoint, headers=headers, json=request | dict(detail="Changed")
            ).status_code
            == 409
        )
        with sessions() as db:
            assert (
                db.scalar(
                    select(store.series.c.number).where(
                        store.series.c.mailbox_id == owner,
                        store.series.c.series == "DLV-2027",
                    )
                )
                == 1
            )
            history = store.history(db, owner, 0)["items"]
            events = [e for e in history if e["document"] == receipt["id"]]
            assert len(events) == 1 and events[0]["actor"] == str(owner)
    print("Concurrent delivery creation and single activity record passed")
    engine.dispose()
    print("Competing quotation deadlines preserved one revision and all other fields")
    print("Document concurrency, owner retention and provisioning checks passed")
    print("Scoped delivery edits and stale revision checks passed")


if __name__ == "__main__":
    run()
