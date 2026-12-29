"""Use an empty, disposable loopback database named documents_tmp."""

from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
import os
from uuid import uuid4

from sqlalchemy import create_engine, select, delete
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
    store = BusinessDocuments(
        sessions=sessions,
        encrypt=lambda s: s[::-1],
        decrypt=lambda s: s[::-1],
        digest=lambda s: s,
        worker_url="http://unused.invalid",
    ).store
    owner = uuid4()
    with sessions.begin() as db:
        db.add(
            Owner(
                id=owner,
                subject="sample",
                tenant_id=uuid4(),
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
    try:
        with sessions.begin() as db:
            db.execute(delete(Owner).where(Owner.id == owner))
    except IntegrityError as exc:
        assert exc.orig.sqlstate == "23503"
    else:
        raise AssertionError("Owner removal must not erase document history")
    with sessions() as db:
        ids = list(db.scalars(select(tables[0].c.id)))
        assert len(ids) == 4
        assert all(store.read(db, owner, key)["revision"] == 1 for key in ids)
    engine.dispose()
    print("Document concurrency, owner retention and provisioning checks passed")


if __name__ == "__main__":
    run()
