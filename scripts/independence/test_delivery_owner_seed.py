"""Group review of two synthetic issuers; no migration runner or live inputs."""

from concurrent.futures import ThreadPoolExecutor
import json
from dataclasses import replace
from threading import Barrier
from uuid import uuid4


def run():
    if not __debug__:
        raise RuntimeError("Assertions required")
    # The lightweight architecture discovery job does not install product or database dependencies.
    from cryptography.fernet import Fernet
    from sqlalchemy import event, select, text
    from sqlalchemy.orm import sessionmaker

    from ithute_business_documents import storage
    from ithute_business_documents.service import BusinessDocuments
    from ithute_document_engine.archive import Save
    from ithute_document_engine.documents import Document
    from ithute_shared.login import initialize
    from ithute_shared.login.organisations import initialize as registry, organisations
    from ithute_shared.login.storage import accounts

    from .delivery_seed import DeliveryV1, DeliveryYearsV2, DeliveryOwnersV3, fingerprint, stage, _read
    from .rehearse import disposable, snapshot
    from .test_customer_profile_seed import reject

    tenant = uuid4()
    company = "Synthetic multi-issuer"
    owners = [(uuid4(), str(uuid4()), f"issuer{i}@example.invalid") for i in range(2)]
    cipher = Fernet(Fernet.generate_key())

    def encrypt(value):
        return cipher.encrypt(value.encode()).decode()

    def decrypt(value):
        return cipher.decrypt(value.encode()).decode()

    archive, series, _, activity, _ = storage.tables

    with disposable() as (fresh, pg):
        source, target, restored = (fresh("delivery_owners_" + n) for n in ("source", "target", "restore"))
        try:
            def directory(engine, active):
                storage.initialize(engine)
                with engine.begin() as db:
                    db.execute(storage.Owner.__table__.insert(), [
                        dict(id=key, tenant_id=tenant, subject=subject, address=address,
                             status="active" if active else "inactive")
                        for key, subject, address in owners
                    ])

            directory(source, True)
            directory(target, False)
            initialize(target, "business_documents")
            registry(target, "business_documents")
            with target.begin() as db:
                db.execute(organisations.insert().values(tenant=str(tenant), name=company, active=False))
                db.execute(accounts.insert(), [
                    dict(id=str(uuid4()), tenant=str(tenant), subject=subject,
                         username=f"issuer{i}", active=False, permissions=[])
                    for i, (_, subject, _) in enumerate(owners)
                ])
            original = BusinessDocuments(sessions=sessionmaker(source), encrypt=encrypt, decrypt=decrypt,
                                         digest=None, worker_url="http://unused.invalid")

            # Independently reviewed serial reservations: reference numbers overlap
            # across owners and years, but document IDs and event IDs must not.
            notes = [[], []]
            counters = [((2025, 2), (2026, 2)), ((2026, 2),)]
            for index, (key, _, _) in enumerate(owners):
                with original.sessions() as db:
                    for year, count in counters[index]:
                        for number in range(1, count + 1):
                            document = Document(kind="delivery", company=company, party=f"Buyer {index}",
                                                issued=f"{year}-12-01", detail=f"Warehouse {year}",
                                                items=[dict(description="Parcel", quantity=number)])
                            document.reference = original.store.next_reference(db, key, document)
                            # Every first number is used, second is an unused reservation.
                            if number == 1:
                                saved = original.store.save(db, key, Save(data=document))
                                (event_id,) = [eid for eid, encrypted in db.execute(
                                    select(activity.c.id, activity.c.event).where(activity.c.mailbox_id == key)
                                ) if json.loads(decrypt(encrypted))["document"] == str(saved["id"])]
                                notes[index].append((saved["id"], event_id, year, number))
                        db.commit()

            with source.connect() as db:
                rows = _read(db, 3, 3)
            manifests = []
            for index, (key, subject, address) in enumerate(owners):
                scoped = [[row for row in batch if row["mailbox_id"] == key] for batch in rows]
                digest = fingerprint(scoped)
                if index == 0:
                    manifests.append(DeliveryYearsV2(tenant, company, subject, key, address,
                                                    counters[index], tuple(notes[index]), digest))
                else:
                    manifests.append(DeliveryV1(tenant, company, subject, key, address, 2026, 2,
                                               tuple((doc, evt, number) for doc, evt, _, number in notes[index]), digest))
            review = DeliveryOwnersV3(tuple(manifests))
            review.validate()
            frozen = snapshot(source)
            empty = snapshot(target)

            def apply(db, evidence=review, write=True):
                return stage(db, source, evidence, decrypt, apply=write)

            with target.begin() as db:
                assert apply(db, write=False) == dict(source=3, matched=0, inserted=0)
                # A partial group or a duplicate claim is not a narrower approval.
                reject(lambda: apply(db, manifests[0], False))
                reject(lambda: apply(db, replace(review, owners=(manifests[0], manifests[0])), False))
                reject(lambda: apply(db, replace(review, owners=(manifests[0], replace(manifests[1], tenant=uuid4()))), False))
                reject(lambda: apply(db, replace(review, owners=(manifests[0], replace(manifests[1], fingerprint="0"*64))), False))
                # A valid digest for the other owner's projection does not authorize it.
                bad = replace(manifests[1], notes=((notes[0][0][0], notes[0][0][1], 1),))
                reject(lambda: apply(db, replace(review, owners=(manifests[0], bad)), False))
            assert snapshot(target) == empty

            # A partial target import remains untouched. The caller may
            # investigate and roll back, but this operation never fills gaps.
            with target.connect() as db:
                tx = db.begin()
                for table, batch in zip((series, archive, activity), rows):
                    db.execute(table.insert(), [row for row in batch if row["mailbox_id"] == owners[0][0]])
                partial = _read(db, 3, 3)
                reject(lambda: apply(db))
                assert _read(db, 3, 3) == partial
                tx.rollback()
            assert snapshot(target) == empty

            # An independently selected source change is rejected, then rolled back.
            with source.connect() as db:
                tx = db.begin()
                db.execute(storage.Owner.__table__.update().where(storage.Owner.id == owners[1][0]).values(subject="changed"))
                assert db.scalar(select(storage.Owner.subject).where(storage.Owner.id == owners[1][0])) == "changed"
                tx.rollback()
            # Commit a synthetic mismatch in a separate source snapshot, not the approved source.
            variant = fresh("delivery_owners_variant")
            try:
                pg("pg_dump", "-Fc", "--schema=business_documents", "-f", "delivery-owners-source.dump", "delivery_owners_source")
                pg("pg_restore", "-e", "-1", "-d", "delivery_owners_variant", "delivery-owners-source.dump")
                with variant.begin() as db:
                    db.execute(archive.update().where(archive.c.id == notes[1][0][0]).values(mailbox_id=owners[0][0]))
                with target.begin() as db:
                    reject(lambda: stage(db, variant, review, decrypt, apply=True))
                assert snapshot(target) == empty
            finally:
                variant.dispose()

            with target.begin() as db:
                db.execute(accounts.update().where(accounts.c.subject == owners[1][1]).values(active=True))
                reject(lambda: apply(db))
                db.execute(accounts.update().where(accounts.c.subject == owners[1][1]).values(active=False))
                assert apply(db, write=False)["inserted"] == 0
            assert snapshot(target) == empty

            # A later write failure must leave neither issuer staged and
            # preserve the caller transaction. Fail rather than alter stored rows.
            failed = []
            # Use the table's declared name to avoid tying the test to formatting.
            def fail_insert(conn, cursor, statement, parameters, context, executemany):
                if statement.startswith("INSERT INTO " + activity.fullname):
                    failed.append(True)
                    raise RuntimeError("synthetic audit failure")
            event.listen(target, "before_cursor_execute", fail_insert)
            try:
                with target.begin() as db:
                    try:
                        apply(db)
                    except RuntimeError as exc:
                        assert str(exc) == "synthetic audit failure"
                    else:
                        raise AssertionError("No failure injected")
                    assert db.scalar(text("SELECT 1")) == 1
                    assert _read(db, 3, 3) == [[], [], []]
            finally:
                event.remove(target, "before_cursor_execute", fail_insert)
            assert failed and snapshot(target) == empty

            # A caller rollback and two competing complete apply requests.
            with target.connect() as db:
                tx = db.begin()
                assert apply(db)["inserted"] == 3
                tx.rollback()
            assert snapshot(target) == empty
            gate = Barrier(2, timeout=10)
            def writer(_):
                with target.begin() as db:
                    gate.wait()
                    return apply(db)
            with ThreadPoolExecutor(max_workers=2) as pool:
                results = list(pool.map(writer, range(2)))
            assert sorted(r["inserted"] for r in results) == [0, 3]
            assert sorted(r["matched"] for r in results) == [0, 3]
            committed = snapshot(target)
            assert snapshot(source) == frozen
            with target.begin() as db:
                assert _read(db, 3, 3) == rows
                assert db.execute(select(storage.Owner.status)).scalars().all() == ["inactive", "inactive"]
                assert all(not active and not permissions for active, permissions in db.execute(
                    select(accounts.c.active, accounts.c.permissions)))

            pg("pg_dump", "-Fc", "-f", "delivery-owners-target.dump", "delivery_owners_target")
            pg("pg_restore", "-e", "-1", "-d", "delivery_owners_restore", "delivery-owners-target.dump")
            with restored.begin() as db:
                assert snapshot(restored) == committed
                assert apply(db) == dict(source=3, matched=3, inserted=0)
            assert snapshot(restored) == committed

            # A later edit or incomplete restored group cannot be overwritten.
            with restored.begin() as db:
                db.execute(archive.update().where(archive.c.id == notes[1][0][0]).values(revision=2))
                before = _read(db, 3, 3)
                reject(lambda: apply(db))
                assert _read(db, 3, 3) == before
            assert snapshot(target) == committed and snapshot(source) == frozen
        finally:
            source.dispose()
            target.dispose()
            restored.dispose()
    print("Delivery v3 matched two inactive issuers, three notes and three annual counters; rollback, race and restored replay passed")


if __name__ == "__main__":
    run()
