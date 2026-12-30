"""Run explicitly with python -m scripts.independence.test_office_hosted_seed."""

from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from threading import Barrier
from uuid import UUID, uuid4


def run():
    if not __debug__:
        raise RuntimeError("Assertions required")
    from cryptography.fernet import Fernet
    from sqlalchemy import Column, MetaData, Table, UniqueConstraint, select, func, text
    from sqlalchemy.orm import Session
    from ithute_imail.persistence.models import Mailbox
    from ithute_imail.persistence.repositories import MailboxRepository
    from ithute_imail.standalone.runtime import digest
    from ithute_office.cloud.models import Snapshot, Revision
    from ithute_office.cloud.recovery import (
        LibraryV1,
        SealedLibraryV1,
        frozen_library,
        history_digest,
        verify_restore,
    )
    from ithute_office.cloud.store import VersionStore, register_versions
    from .office_hosted_seed import HostedOwnerV1, stage_hosted
    from .rehearse import disposable
    from .test_customer_profile_seed import reject

    fields = (
        "id",
        "tenant_id",
        "domain_id",
        "created_by_user_id",
        "address",
        "local_part",
        "status",
        "storage_type",
    )
    mailboxes = Table(
        "mailboxes",
        MetaData(),
        *(
            Column(
                name,
                Mailbox.__table__.c[name].type,
                nullable=False,
                primary_key=name == "id",
            )
            for name in fields
        ),
        UniqueConstraint("address"),
        UniqueConstraint("domain_id", "local_part"),
    )
    owners = tuple(
        HostedOwnerV1(uuid4(), uuid4(), uuid4(), uuid4(), f"user@{name}.invalid")
        for name in ("one", "two")
    )
    first, second = owners
    document = uuid4().hex
    library = LibraryV1(tuple((item.scope(), document, "pptx", 1) for item in owners))
    table = register_versions(MetaData())
    codec = Fernet(Fernet.generate_key())
    calls = []

    def decrypt(value):
        calls.append(True)
        return codec.decrypt(value.encode()).decode()

    store = VersionStore(table, lambda s: codec.encrypt(s.encode()).decode(), decrypt)
    total = select(func.count()).select_from(table)
    with disposable() as (fresh, pg):
        before, after, source, target, restored = [
            fresh("hosted_" + name)
            for name in ("before", "after", "versions", "staged", "copy")
        ]

        def project(engine, entries):
            mailboxes.create(engine)
            with engine.begin() as db:
                for item in entries:
                    db.execute(
                        mailboxes.insert().values(
                            id=item.mailbox,
                            tenant_id=item.tenant,
                            domain_id=item.domain,
                            created_by_user_id=item.creator,
                            address=item.address,
                            local_part="user",
                            status="active",
                            storage_type="internal",
                        )
                    )
                    assert (
                        MailboxRepository(db, item.tenant, item.mailbox).office_owner(
                            digest
                        )
                        == item.scope()
                    )

        project(before, owners)
        project(after, owners)
        table.create(source)
        table.create(target)
        with Session(source) as db:
            for index, item in enumerate(owners):
                assert (
                    store.write(
                        db,
                        item.scope(),
                        Snapshot(
                            address=item.address,
                            scope=item.scope(),
                            document=document,
                            kind="pptx",
                            previous=0,
                            title="Fixture",
                            pages=[dict(title="Page", text=str(index), cells={})],
                        ),
                    )["revision"]
                    == 1
                )
        with frozen_library(source) as (_, rows):
            seal = SealedLibraryV1(library, history_digest(library, rows))

        def check(db, reviewed=owners, evidence=seal, destination=after, apply=True):
            return stage_hosted(
                db,
                source,
                evidence,
                reviewed,
                before,
                destination,
                decrypt,
                apply=apply,
            )

        with target.begin() as db:
            for row in (
                (),
                owners[:1],
                (first, first),
                (first, replace(second, mailbox=uuid4())),
                (first, replace(second, tenant=first.tenant)),
                (first, replace(second, domain=first.domain)),
                (first, replace(second, creator=UUID(int=0))),
                (first, replace(second, address=first.address)),
            ):
                reject(lambda: check(db, row))
            reject(lambda: check(db, evidence=library))
            reject(lambda: check(db, destination=before))
            reject(lambda: check(db, evidence=replace(seal, digest="0" * 64)))
            assert not calls and db.scalar(total) == 0
            assert check(db, apply=False) == dict(source=2, matched=0, inserted=0)
            assert check(db) == dict(source=2, matched=0, inserted=2)
            db.rollback()
        gate = Barrier(2)

        def compete(_):
            with target.begin() as db:
                gate.wait(timeout=10)
                return check(db)["inserted"]

        with ThreadPoolExecutor(2) as workers:
            assert sorted(workers.map(compete, range(2))) == [0, 2]
        pg("pg_dump", "-Fc", "-f", "versions.dump", "hosted_staged")
        pg("pg_restore", "-e", "-1", "-d", "hosted_copy", "versions.dump")
        assert verify_restore(source, restored, seal) == dict(
            owners=2, documents=2, revisions=2
        )
        with restored.begin() as db:
            assert check(db) == dict(source=2, matched=2, inserted=0)
        with Session(restored) as db:
            for index, item in enumerate(owners):
                request = Revision(
                    address=item.address,
                    scope=item.scope(),
                    document=document,
                    kind="pptx",
                    revision=1,
                )
                assert store.read(db, item.scope(), request)["pages"][0]["text"] == str(
                    index
                )
        for engine in (before, after):
            for drift, original in [
                (dict(tenant_id=second.tenant), dict(tenant_id=first.tenant)),
                (
                    dict(created_by_user_id=uuid4()),
                    dict(created_by_user_id=first.creator),
                ),
                (dict(domain_id=uuid4()), dict(domain_id=first.domain)),
                (dict(address="other@one.invalid"), dict(address=first.address)),
                (dict(local_part="other"), dict(local_part="user")),
                (dict(status="suspended"), dict(status="active")),
                (dict(storage_type="external"), dict(storage_type="internal")),
            ]:
                statement = mailboxes.update().where(mailboxes.c.id == first.mailbox)
                with engine.begin() as db:
                    assert db.execute(statement.values(**drift)).rowcount == 1
                calls.clear()
                with restored.begin() as db:
                    reject(lambda: check(db, apply=False))
                    reject(lambda: check(db))
                    assert not calls and db.scalar(total) == 2
                with engine.begin() as db:
                    assert db.execute(statement.values(**original)).rowcount == 1
        extra = HostedOwnerV1(uuid4(), uuid4(), uuid4(), uuid4(), "user@extra.invalid")
        for index, (entries, change) in enumerate(
            (
                (owners[:1], None),
                ((*owners, extra), None),
                (owners, "ALTER TABLE mailboxes ENABLE ROW LEVEL SECURITY"),
                (owners, "ALTER TABLE mailboxes ADD COLUMN unrelated text"),
                (owners, "ALTER TABLE mailboxes DROP CONSTRAINT mailboxes_address_key"),
            )
        ):
            altered = fresh("hosted_drift_" + str(index))
            project(altered, entries)
            if change:
                with altered.begin() as db:
                    db.execute(text(change))
            calls.clear()
            with restored.begin() as db:
                reject(lambda: check(db, destination=altered))
                assert not calls and db.scalar(total) == 2
            altered.dispose()
        with restored.begin() as db:
            assert check(db)["matched"] == 2
        for engine in (before, after, source, target, restored):
            engine.dispose()
    print(
        "Hosted Office ownership passed two tenants, replay, drift, rollback and restore"
    )


if __name__ == "__main__":
    run()
