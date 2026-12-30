"""Run explicitly with python -m scripts.independence.test_delivery_seed."""

from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
import json
from threading import Barrier
from uuid import uuid4


def run():
    from .test_organisation_seed import check_product_pin

    if not __debug__:
        raise RuntimeError("Assertions required")
    from time import time
    from cryptography.fernet import Fernet
    from fastapi.testclient import TestClient
    from ithute_shared import ProductSession
    from ithute_business_documents import create_app
    from sqlalchemy import select, text
    from sqlalchemy.exc import IntegrityError, OperationalError
    from sqlalchemy.orm import sessionmaker
    from ithute_business_documents import storage
    from ithute_business_documents.service import BusinessDocuments
    from ithute_document_engine.archive import Save
    from ithute_document_engine.documents import Document
    from ithute_shared.login import initialize
    from ithute_shared.login.organisations import initialize as registry, organisations
    from ithute_shared.login.storage import accounts, deployment
    from .delivery_seed import DeliveryV1, stage, fingerprint, _read
    from .rehearse import disposable
    from .test_customer_profile_seed import reject

    tenant, owner, subject = uuid4(), uuid4(), str(uuid4())
    address = "delivery@example.invalid"
    company = "Synthetic Logistics"
    archive, series, _, activity, _ = storage.tables
    cipher = Fernet(Fernet.generate_key())

    def encrypt(value):
        return cipher.encrypt(value.encode()).decode()

    def decrypt(value):
        return cipher.decrypt(value.encode()).decode()

    def service(engine):
        return BusinessDocuments(
            sessions=sessionmaker(engine),
            encrypt=encrypt,
            decrypt=decrypt,
            digest=None,
            worker_url="http://unused.invalid",
        )

    with disposable() as (fresh, pg):
        source, target, copy = [
            fresh("notes_" + suffix) for suffix in ("source", "target", "copy")
        ]
        initialize(target, "business_documents")
        registry(target, "business_documents")
        for engine, status in ((source, "active"), (target, "inactive")):
            storage.initialize(engine)
            with engine.begin() as db:
                db.execute(
                    storage.Owner.__table__.insert().values(
                        id=owner,
                        tenant_id=tenant,
                        subject=subject,
                        address=address,
                        status=status,
                    )
                )
        with target.begin() as db:
            db.execute(
                organisations.insert().values(
                    tenant=str(tenant), name=company, active=False
                )
            )
            db.execute(
                accounts.insert().values(
                    id=str(uuid4()),
                    tenant=str(tenant),
                    subject=subject,
                    username="fixture",
                    active=False,
                    permissions=[],
                )
            )
        original = service(source)
        notes = []
        with original.sessions.begin() as db:
            for number in range(1, 5):
                doc = Document(
                    kind="delivery",
                    company=company,
                    party="Synthetic buyer",
                    issued="2026-02-01",
                    detail="Warehouse",
                    items=[dict(description="Parcel", quantity=number)],
                )
                doc.reference = original.store.next_reference(db, owner, doc)
                # Reserved but unused numbers must not be reissued.
                if number in (2, 4):
                    continue
                result = original.store.save(db, owner, Save(data=doc), commit=False)
                (event_id,) = [
                    key
                    for key, event in db.execute(
                        select(activity.c.id, activity.c.event)
                    )
                    if json.loads(decrypt(event))["document"] == str(result["id"])
                ]
                notes.append((result["id"], event_id, number))
            rows = _read(db, 2)
        approval = DeliveryV1(
            tenant,
            company,
            subject,
            owner,
            address,
            2026,
            4,
            tuple(notes),
            fingerprint(rows),
        )
        assert "Synthetic buyer" not in repr(rows) and address not in repr(approval)

        def apply(db, review=approval, reader=decrypt):
            return stage(db, source, review, reader, apply=True)

        # A frozen target must never mask another writer activating the issuer.
        stale = target.execution_options(isolation_level="REPEATABLE READ")
        with stale.begin() as db:
            assert db.scalar(select(organisations.c.active)) is False
            with target.begin() as other:
                other.execute(organisations.update().values(active=True))
            reject(lambda: stage(db, source, approval, decrypt))
            reject(lambda: apply(db))
        with target.begin() as db:
            db.execute(organisations.update().values(active=False))
        with target.execution_options(isolation_level="AUTOCOMMIT").begin() as db:
            reject(lambda: apply(db))
        unlocked = source.execution_options(isolation_level="AUTOCOMMIT")
        with target.begin() as db:
            reject(lambda: stage(db, unlocked, approval, decrypt, apply=True))

        with source.begin() as db:
            reject(lambda: apply(db))
        with target.begin() as db:
            assert stage(db, source, approval, decrypt) == dict(
                source=2, matched=0, inserted=0
            )
            assert not any(_read(db, 2))
            for changes in (
                dict(tenant=uuid4()),
                dict(company="Other"),
                dict(subject="other"),
                dict(mailbox=uuid4()),
                dict(address="other@example.invalid"),
                dict(year=2025),
                dict(counter=2),
                dict(counter=3),
                dict(counter=True),
                dict(notes=(notes[0], notes[0])),
                dict(notes=(notes[0],)),
                dict(
                    notes=((notes[0][0], notes[1][1], 1), (notes[1][0], notes[0][1], 3))
                ),
                dict(fingerprint="0" * 64),
            ):
                reject(lambda: apply(db, replace(approval, **changes)))
            reject(lambda: apply(db, reader=Fernet(Fernet.generate_key()).decrypt))
            reject(lambda: stage(db, source, approval, decrypt, apply=1))
            db.execute(text("SET LOCAL lock_timeout = '2s'"))
            assert apply(db)["inserted"] == 2
            check_product_pin(target)
            # Hold the staged transaction open. Another connection must not
            # be able to activate any of the three ownership records.
            for activation in (
                organisations.update().values(active=True),
                accounts.update().values(active=True),
                storage.Owner.__table__.update().values(status="active"),
            ):
                with target.begin() as other:
                    other.execute(text("SET LOCAL lock_timeout = '150ms'"))
                    try:
                        other.execute(activation)
                    except OperationalError as error:
                        assert error.orig.sqlstate == "55P03"
                        other.rollback()
                    else:
                        raise AssertionError("Concurrent activation was possible")
            assert db.scalar(text("SHOW lock_timeout")) == "2s"
            assert _read(db, 2) == rows
            db.rollback()
        for mutation in (
            text(
                "CREATE TABLE public.unreviewed (note uuid REFERENCES "
                "business_documents.imail_archive(id))"
            ),
            text(
                "ALTER TABLE business_documents.imail_archive ALTER CONSTRAINT "
                "imail_archive_mailbox_id_fkey DEFERRABLE INITIALLY DEFERRED"
            ),
            text(
                "ALTER TABLE business_documents.imail_series "
                "DROP CONSTRAINT imail_series_mailbox_id_fkey, "
                "ADD FOREIGN KEY (mailbox_id) REFERENCES business_documents.mailboxes(id) "
                "ON DELETE RESTRICT ON UPDATE CASCADE"
            ),
            text(
                "ALTER TABLE business_documents.imail_reviews "
                "DROP CONSTRAINT imail_reviews_document_fkey"
            ),
            text(
                "ALTER TABLE business_documents.imail_activity DROP CONSTRAINT imail_activity_mailbox_id_fkey"
            ),
            text(
                "ALTER TABLE business_documents.mailboxes DROP CONSTRAINT mailboxes_tenant_id_subject_key"
            ),
            accounts.update().values(active=True),
            accounts.update().values(permissions=["documents.read"]),
            organisations.update().values(active=True),
            deployment.update().values(product="office"),
            storage.Owner.__table__.update().values(status="active"),
            storage.Owner.__table__.update().values(tenant_id=uuid4()),
            text(
                "ALTER TABLE business_documents.imail_archive ENABLE ROW LEVEL SECURITY"
            ),
            text(
                "ALTER TABLE business_documents.imail_series ADD COLUMN unsafe integer"
            ),
            series.insert().values(mailbox_id=owner, series="DLV-2026", number=4),
        ):
            with target.begin() as db:
                db.execute(mutation)
                reject(lambda: stage(db, source, approval, decrypt))
                reject(lambda: apply(db))
                db.rollback()
        with target.begin() as db:
            db.execute(
                text(
                    "ALTER TABLE business_documents.imail_activity ADD CONSTRAINT fail_late CHECK(false)"
                )
            )
            try:
                apply(db)
            except IntegrityError:
                pass
            else:
                raise AssertionError("Failed activity was ignored")
            assert not any(_read(db, 2))
            db.rollback()
        # Never omit related review history or stage from a mixed source.
        reviews = storage.tables[4]
        with source.begin() as db:
            db.execute(
                reviews.insert().values(
                    document=notes[0][0], revision=1, reviewer=owner, status="pending"
                )
            )
        with target.begin() as db:
            reject(lambda: apply(db))
            assert not any(_read(db, 2))
        with source.begin() as db:
            db.execute(reviews.delete().where(reviews.c.document == notes[0][0]))
        # Reapprove the changed digest to exercise semantic checks independently.
        with source.begin() as db:
            first = db.execute(select(archive).where(archive.c.id == notes[0][0])).one()
            event = db.scalar(
                select(activity.c.event).where(activity.c.id == notes[0][1])
            )
        changed = json.loads(decrypt(event))
        changed["actor"] = str(uuid4())
        payload = json.loads(decrypt(first.payload))

        def amended(**changes):
            return encrypt(
                Document.model_validate({**payload, **changes}).model_dump_json()
            )

        for table, key, column, previous, value in (
            (archive, first.id, "payload", first.payload, amended(customer_id=uuid4())),
            (
                archive,
                first.id,
                "payload",
                first.payload,
                amended(reference="DLV-2026-000003"),
            ),
            (
                archive,
                first.id,
                "payload",
                first.payload,
                amended(company="Another issuer"),
            ),
            (archive, first.id, "payload", first.payload, amended(logo="asset")),
            (archive, first.id, "revision", 1, 2),
            (archive, first.id, "caption", first.caption, encrypt("Different")),
            (archive, first.id, "payload", first.payload, encrypt("invalid")),
            (activity, notes[0][1], "event", event, encrypt(json.dumps(changed))),
        ):
            statement = table.update().where(table.c.id == key)
            with source.begin() as db:
                db.execute(statement.values({column: value}))
                drift = replace(approval, fingerprint=fingerprint(_read(db, 2)))
            with target.begin() as db:
                reject(lambda: apply(db, drift))
                assert not any(_read(db, 2))
            with source.begin() as db:
                db.execute(statement.values({column: previous}))
        with source.begin() as db:
            assert _read(db, 2) == rows
        with source.begin() as db:
            event_row = dict(
                db.execute(select(activity).where(activity.c.id == notes[0][1]))
                .mappings()
                .one()
            )
            db.execute(activity.delete().where(activity.c.id == event_row["id"]))
            incomplete = replace(approval, fingerprint=fingerprint(_read(db, 2)))
        with target.begin() as db:
            reject(lambda: apply(db, incomplete))
            assert not any(_read(db, 2))
        with source.begin() as db:
            db.execute(activity.insert().values(**event_row))
            assert _read(db, 2) == rows
        gate = Barrier(2)

        def race(_):
            with target.begin() as db:
                gate.wait(timeout=10)
                return apply(db)["inserted"]

        with ThreadPoolExecutor(2) as pool:
            assert sorted(pool.map(race, range(2))) == [0, 2]
        pg("pg_dump", "-Fc", "-f", "notes.dump", "notes_target")
        pg("pg_restore", "-e", "-1", "-d", "notes_copy", "notes.dump")

        async def verify(token):
            return ProductSession(
                "business_documents",
                subject,
                str(tenant),
                frozenset({"documents.read", "documents.write"}),
                int(time()) + 120,
            )

        for engine in (target, copy):
            with engine.begin() as db:
                assert apply(db) == dict(source=2, matched=2, inserted=0)
                assert _read(db, 2) == rows
                db.execute(series.update().values(number=1))
                reject(lambda: apply(db))
                db.rollback()
            restored = service(engine)
            # Even a simulated writer grant cannot open the staged issuer.
            with TestClient(create_app(verify=verify, service=restored)) as client:
                client.headers["Authorization"] = "Bearer writer"
                path = f"/api/v1/business_documents/tenants/{tenant}"
                assert client.get(f"{path}/documents/{notes[0][0]}").status_code == 403
                assert client.get(f"{path}/delivery-notes").status_code == 403
            with restored.sessions() as db:
                for key, _, number in notes:
                    current = restored.store.read(db, owner, key)
                    assert current["data"].items[0].quantity == number
                    assert current["data"].reference == f"DLV-2026-{number:06d}"
                assert (
                    restored.store.next_reference(db, owner, doc) == "DLV-2026-000005"
                )
                db.rollback()
            with engine.begin() as db:
                assert _read(db, 2) == rows
        with source.begin() as db:
            db.execute(text(
                "ALTER TABLE business_documents.imail_activity ALTER CONSTRAINT "
                "imail_activity_mailbox_id_fkey DEFERRABLE"
            ))
        with target.begin() as db:
            reject(lambda: stage(db, source, approval, decrypt))
            reject(lambda: apply(db))
            assert _read(db, 2) == rows
        with source.begin() as db:
            db.execute(text(
                "ALTER TABLE business_documents.imail_activity ALTER CONSTRAINT "
                "imail_activity_mailbox_id_fkey NOT DEFERRABLE"
            ))
        with target.begin() as db:
            assert apply(db)["matched"] == 2
        with source.begin() as db:
            db.execute(text("CREATE TABLE public.unrelated (id uuid PRIMARY KEY)"))
        with target.begin() as db:
            reject(lambda: apply(db))
            assert _read(db, 2) == rows
        for engine in (source, target, copy):
            engine.dispose()
    print(
        "Delivery v1 passed owner, reference, audit, rollback, concurrency, replay and restore checks"
    )


if __name__ == "__main__":
    run()
