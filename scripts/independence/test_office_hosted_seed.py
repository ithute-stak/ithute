"""Run explicitly with python -m scripts.independence.test_office_hosted_seed."""

from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from datetime import datetime, timedelta, timezone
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
    from .office_authority_seed import (
        AuthorityV1,
        CreatorV2,
        SplitAuthorityV2,
        stage_authorized,
    )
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

        authority = fresh("hosted_authority")
        captured = datetime.now(timezone.utc)
        start = captured - timedelta(days=10)
        records = tuple(
            AuthorityV1(item, uuid4(), *(start + timedelta(days=k) for k in range(6)))
            for item in owners
        )
        with authority.begin() as db:
            db.execute(text("""
                CREATE TABLE tenants(id uuid PRIMARY KEY, status text NOT NULL,
                    approved_at timestamptz, rejected_at timestamptz);
                CREATE TABLE users(id uuid PRIMARY KEY, is_active boolean NOT NULL,
                    created_at timestamptz NOT NULL);
                CREATE TABLE tenant_memberships(id uuid PRIMARY KEY,
                    tenant_id uuid NOT NULL REFERENCES tenants(id), user_id uuid NOT NULL REFERENCES users(id),
                    role text NOT NULL, status text NOT NULL, created_at timestamptz NOT NULL,
                    UNIQUE (tenant_id,user_id));
                CREATE TABLE domains(id uuid PRIMARY KEY, tenant_id uuid NOT NULL REFERENCES tenants(id),
                    created_by_user_id uuid NOT NULL REFERENCES users(id), ascii_name text NOT NULL UNIQUE,
                    status text NOT NULL, mail_enabled boolean NOT NULL, created_at timestamptz NOT NULL,
                    ownership_verified_at timestamptz);
                CREATE TABLE mailboxes(id uuid PRIMARY KEY, tenant_id uuid NOT NULL REFERENCES tenants(id),
                    domain_id uuid NOT NULL REFERENCES domains(id), created_by_user_id uuid NOT NULL REFERENCES users(id),
                    address text NOT NULL UNIQUE, created_at timestamptz NOT NULL);
            """))
            for record in records:
                item = record.owner
                params = dict(
                    tenant=item.tenant,
                    user=item.creator,
                    domain=item.domain,
                    name=item.address.split("@")[1],
                    box=item.mailbox,
                    address=item.address,
                    membership=record.membership,
                    approved=record.approved,
                    joined=record.joined,
                    user_created=record.user_created,
                    domain_created=record.domain_created,
                    verified=record.verified,
                    mailbox_created=record.mailbox_created,
                )
                for statement in (
                    "INSERT INTO users VALUES (:user,true,:user_created)",
                    "INSERT INTO tenants VALUES (:tenant,'active',:approved,NULL)",
                    "INSERT INTO tenant_memberships VALUES (:membership,:tenant,:user,'tenant_admin','active',:joined)",
                    "INSERT INTO domains VALUES (:domain,:tenant,:user,:name,'verified',true,:domain_created,:verified)",
                    "INSERT INTO mailboxes VALUES (:box,:tenant,:domain,:user,:address,:mailbox_created)",
                ):
                    db.execute(text(statement), params)

        def strict(db, evidence=records, cutoff=captured, apply=True):
            return stage_authorized(
                db,
                source,
                seal,
                evidence,
                before,
                after,
                decrypt,
                authority=authority,
                captured=cutoff,
                apply=apply,
            )

        def challenge_authority(engine, existing):
            calls.clear()
            for mutation, undo in (
                (
                    "UPDATE tenants SET rejected_at=approved_at",
                    "UPDATE tenants SET rejected_at=NULL",
                ),
                ("UPDATE users SET is_active=false", "UPDATE users SET is_active=true"),
                (
                    "UPDATE tenant_memberships SET role='member'",
                    "UPDATE tenant_memberships SET role='tenant_admin'",
                ),
                (
                    "UPDATE domains SET mail_enabled=false",
                    "UPDATE domains SET mail_enabled=true",
                ),
                (
                    "UPDATE domains SET ownership_verified_at=NULL",
                    "UPDATE domains SET ownership_verified_at=created_at + interval '1 day'",
                ),
                (
                    "UPDATE mailboxes SET tenant_id=:second WHERE id=:first",
                    "UPDATE mailboxes SET tenant_id=:tenant WHERE id=:first",
                ),
                (
                    "ALTER TABLE users ENABLE ROW LEVEL SECURITY",
                    "ALTER TABLE users DISABLE ROW LEVEL SECURITY",
                ),
                (
                    "ALTER TABLE users ADD COLUMN unrelated text",
                    "ALTER TABLE users DROP COLUMN unrelated",
                ),
            ):
                data = dict(
                    first=first.mailbox, tenant=first.tenant, second=second.tenant
                )
                with authority.begin() as proof:
                    proof.execute(text(mutation), data)
                with engine.begin() as db:
                    reject(lambda: strict(db, apply=False))
                    reject(lambda: strict(db))
                    assert db.scalar(total) == existing and not calls
                with authority.begin() as proof:
                    proof.execute(text(undo), data)
            with engine.begin() as db:
                reject(lambda: strict(db, cutoff=captured - timedelta(days=1)))
                reject(
                    lambda: strict(
                        db, (replace(records[0], verified=captured), records[1])
                    )
                )
                reject(lambda: strict(db, (records[0], records[0])))
                assert db.scalar(total) == existing and not calls

        challenge_authority(target, 0)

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
        with target.begin() as db:
            assert strict(db, apply=False) == dict(source=2, matched=0, inserted=0)
            assert strict(db)["inserted"] == 2
            db.rollback()
        gate = Barrier(2)

        def compete(_):
            with target.begin() as db:
                gate.wait(timeout=10)
                return check(db)["inserted"]

        with ThreadPoolExecutor(2) as workers:
            assert sorted(workers.map(compete, range(2))) == [0, 2]

        # Preserve the original two-writer test and independently exercise
        # both contenders through the full parent checks on an empty store.
        alternate = fresh("hosted_strict")
        table.create(alternate)

        def authorized_write(_):
            with alternate.begin() as db:
                gate.wait(timeout=10)
                return strict(db)["inserted"]

        with ThreadPoolExecutor(2) as workers:
            assert sorted(workers.map(authorized_write, range(2))) == [0, 2]
        assert verify_restore(source, alternate, seal) == dict(
            owners=2, documents=2, revisions=2
        )
        alternate.dispose()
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
        challenge_authority(restored, 2)
        with restored.begin() as db:
            assert strict(db) == dict(source=2, matched=2, inserted=0)
        # A separate synthetic approval history for the first domain. Keep
        # the second on v1 to check mixed evidence and tenant separation.
        original = records[0]
        dns = CreatorV2(uuid4(), uuid4(), "dns_admin", start, original.joined)
        mail = CreatorV2(
            first.creator,
            original.membership,
            "mail_admin",
            original.user_created,
            original.verified + timedelta(hours=1),
        )
        proof = SplitAuthorityV2(
            first,
            dns,
            mail,
            original.approved,
            original.domain_created,
            original.verified,
            original.mailbox_created,
        )
        separate = (proof, records[1])
        with authority.begin() as db:
            for stmt in (
                "INSERT INTO users VALUES (:dns,true,:created)",
                "INSERT INTO tenant_memberships VALUES (:membership,:tenant,:dns,'dns_admin','active',:joined)",
                "UPDATE domains SET created_by_user_id=:dns WHERE id=:domain",
                "UPDATE tenant_memberships SET role='mail_admin',created_at=:mail_joined WHERE id=:mail_member",
            ):
                db.execute(
                    text(stmt),
                    dict(
                        dns=dns.user,
                        tenant=first.tenant,
                        domain=first.domain,
                        created=dns.created,
                        membership=dns.membership,
                        joined=dns.joined,
                        mail_joined=mail.joined,
                        mail_member=mail.membership,
                    ),
                )
        split = fresh("hosted_split")
        table.create(split)
        calls.clear()
        with split.begin() as db:
            reject(lambda: strict(db))
            for change in (
                dict(domain_admin=replace(dns, role="mail_admin")),
                dict(mailbox_admin=replace(mail, role="dns_admin")),
                dict(mailbox_admin=replace(mail, role="auditor")),
                dict(domain_admin=replace(dns, joined=original.mailbox_created)),
                dict(domain_admin=replace(dns, membership=mail.membership)),
                dict(mailbox_admin=replace(mail, user=second.creator)),
                dict(domain_admin=replace(dns, user=second.creator)),
                dict(mailbox_admin=replace(mail, joined=captured)),
                dict(verified=captured),
            ):
                reject(lambda: strict(db, (replace(proof, **change), records[1])))
            assert not calls and db.scalar(total) == 0
        # Reject a role mismatch even if the substituted role would also suffice.
        with authority.begin() as db:
            db.execute(
                text("UPDATE tenant_memberships SET role='tenant_admin' WHERE id=:key"),
                dict(key=dns.membership),
            )
        with split.begin() as db:
            reject(lambda: strict(db, separate))
            assert not calls and db.scalar(total) == 0
        with authority.begin() as db:
            db.execute(
                text("UPDATE tenant_memberships SET role='dns_admin' WHERE id=:key"),
                dict(key=dns.membership),
            )
        with split.begin() as db:
            assert strict(db, separate, apply=False)["inserted"] == 0
            assert db.scalar(total) == 0
            assert strict(db, separate)["inserted"] == 2
            db.rollback()

        def competing_split(_):
            with split.begin() as db:
                gate.wait(timeout=10)
                return strict(db, separate)["inserted"]

        with ThreadPoolExecutor(2) as workers:
            assert sorted(workers.map(competing_split, range(2))) == [0, 2]
        assert verify_restore(source, split, seal) == dict(
            owners=2, documents=2, revisions=2
        )
        with restored.begin() as db:
            assert strict(db, separate) == dict(source=2, matched=2, inserted=0)
        split.dispose()
        authority.dispose()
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
        "Hosted Office v1 and split authority v2 passed two tenants, replay, drift, rollback and restore"
    )


if __name__ == "__main__":
    run()
