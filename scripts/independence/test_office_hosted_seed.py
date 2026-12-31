"""Run explicitly with python -m scripts.independence.test_office_hosted_seed."""

from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from datetime import datetime, timedelta, timezone
from threading import Barrier
from unittest.mock import patch
from uuid import UUID, uuid4


def run():
    if not __debug__:
        raise RuntimeError("Assertions required")
    from cryptography.fernet import Fernet
    from fastapi import HTTPException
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
        CreationV3,
        SplitAuthorityV2,
        stage_authorized,
        rotate_authorized,
    )
    from .mailbox_fixtures import AUTHORITY_SCHEMA, CREATION_SCHEMA, create_event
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
            db.execute(text(AUTHORITY_SCHEMA))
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

        def change_during_copy(engine, operation, projection, change, undo):
            # Commit another writer's change only after a real target insert.
            # Even a caller that catches the exception and commits must retain
            # its earlier work and no Office rows from this attempt.
            from sqlalchemy import event

            changed = False

            def on_insert(conn, cursor, statement, params, context, many):
                nonlocal changed
                if context.isinsert and not changed:
                    with projection.begin() as concurrent:
                        assert concurrent.execute(change).rowcount == 1
                    changed = True

            try:
                with engine.begin() as db:
                    assert db.scalar(total) == 0
                    db.execute(text("SET LOCAL application_name = 'office_fixture'"))
                    event.listen(db, "after_cursor_execute", on_insert)
                    try:
                        reject(lambda: operation(db))
                    finally:
                        event.remove(db, "after_cursor_execute", on_insert)
                    assert changed and db.scalar(total) == 0
                    assert db.scalar(text("SHOW application_name")) == "office_fixture"
                with engine.connect() as db:
                    assert db.scalar(total) == 0
            finally:
                if changed:
                    with projection.begin() as concurrent:
                        assert concurrent.execute(undo).rowcount == 1

        key = records[0].membership
        role = text("UPDATE tenant_memberships SET role=:role WHERE id=:key")
        change_during_copy(
            target,
            strict,
            authority,
            role.bindparams(key=key, role="member"),
            role.bindparams(key=key, role="tenant_admin"),
        )
        owner_change = mailboxes.update().where(mailboxes.c.id == first.mailbox)
        for directory in (before, after):
            change_during_copy(
                target,
                check,
                directory,
                owner_change.values(tenant_id=second.tenant),
                owner_change.values(tenant_id=first.tenant),
            )
        version = table.update().where(table.c.owner == first.scope())
        with source.connect() as db:
            created = db.scalar(
                select(table.c.created).where(table.c.owner == first.scope())
            )
        change_during_copy(
            target,
            strict,
            source,
            version.values(created=created + timedelta(seconds=1)),
            version.values(created=created),
        )

        def change_during_read(engine, operation, *, rotation=False):
            # A preview or replay performs no INSERT. Advance a separate
            # directory immediately after validating a revision instead.
            from . import office_seed, office_rotation

            impl = office_rotation if rotation else office_seed
            validate = impl._validate
            changed = False

            def validate_and_move(*args):
                nonlocal changed
                result = validate(*args)
                if not changed:
                    with after.begin() as other:
                        assert (
                            other.execute(
                                owner_change.values(tenant_id=second.tenant)
                            ).rowcount
                            == 1
                        )
                    changed = True
                return result

            try:
                with engine.begin() as db:
                    original = db.execute(select(table).order_by(table.c.owner)).all()
                    with patch.object(impl, "_validate", validate_and_move):
                        reject(lambda: operation(db))
                    assert changed
                    assert (
                        db.execute(select(table).order_by(table.c.owner)).all()
                        == original
                    )
            finally:
                if changed:
                    with after.begin() as other:
                        assert (
                            other.execute(
                                owner_change.values(tenant_id=first.tenant)
                            ).rowcount
                            == 1
                        )

        change_during_read(target, lambda db: strict(db, apply=False))
        calls.clear()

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
        change_during_read(restored, strict)
        calls.clear()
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

        # The hosted key-change path must check the same independent snapshots
        # on first use and on replay, including after restoring the target.
        rotated = fresh("hosted_rotated")
        copy = fresh("hosted_rotated_copy")
        table.create(rotated)
        new = Fernet(Fernet.generate_key())

        def rotate(
            db, evidence=separate, cutoff=captured, destination=after, **options
        ):
            return rotate_authorized(
                db,
                source,
                seal,
                evidence,
                before,
                destination,
                codec,
                new,
                authority=authority,
                captured=cutoff,
                **options,
            )

        def challenge_rotation(engine, replay=None):
            existing = 2 if replay else 0
            with patch(
                "scripts.independence.office_rotation._read",
                side_effect=AssertionError("Decoded before approval"),
            ):
                with engine.begin() as db:
                    reject(lambda: rotate(db, records, replay=replay))
                    reject(
                        lambda: rotate(
                            db, cutoff=captured - timedelta(hours=1), replay=replay
                        )
                    )
                    reject(lambda: rotate(db, destination=before, replay=replay))
                    if replay:
                        reject(lambda: rotate(db, replay=replay.replacement))
                        reject(
                            lambda: rotate(
                                db, replay=replay, cutoff=captured + timedelta(hours=1)
                            )
                        )
                        reject(
                            lambda: rotate(
                                db, replay=replace(replay, original=replay.replacement)
                            )
                        )
                    assert db.scalar(total) == existing
                update = text("UPDATE tenant_memberships SET role=:role WHERE id=:key")
                with authority.begin() as db:
                    assert (
                        db.execute(
                            update, dict(role="tenant_admin", key=dns.membership)
                        ).rowcount
                        == 1
                    )
                with engine.begin() as db:
                    reject(lambda: rotate(db, apply=True, replay=replay))
                    if replay:
                        # The new role is valid independently but was never part
                        # of the retained key-change approval.
                        changed = replace(
                            proof, domain_admin=replace(dns, role="tenant_admin")
                        )
                        reject(
                            lambda: rotate(
                                db, (changed, records[1]), apply=True, replay=replay
                            )
                        )
                    assert db.scalar(total) == existing
                with authority.begin() as db:
                    db.execute(update, dict(role="dns_admin", key=dns.membership))
                update = mailboxes.update().where(mailboxes.c.id == first.mailbox)
                for directory in (before, after):
                    with directory.begin() as db:
                        assert (
                            db.execute(update.values(tenant_id=second.tenant)).rowcount
                            == 1
                        )
                    with engine.begin() as db:
                        reject(lambda: rotate(db, replay=replay))
                        reject(lambda: rotate(db, apply=True, replay=replay))
                        assert db.scalar(total) == existing
                    with directory.begin() as db:
                        db.execute(update.values(tenant_id=first.tenant))

        challenge_rotation(rotated)
        change_during_copy(
            rotated,
            lambda db: rotate(db, apply=True),
            authority,
            role.bindparams(key=dns.membership, role="tenant_admin"),
            role.bindparams(key=dns.membership, role="dns_admin"),
        )
        with rotated.begin() as db:
            preview = rotate(db)
            assert (
                preview.source,
                preview.matched,
                preview.inserted,
                preview.candidate,
            ) == (2, 0, 0, None)
            assert db.scalar(total) == 0
            assert rotate(db, apply=True).inserted == 2
            db.rollback()
        with rotated.begin() as db:
            assert db.scalar(total) == 0

        def compete_rotation(_):
            with rotated.begin() as db:
                gate.wait(timeout=10)
                try:
                    return rotate(db, apply=True)
                except ValueError as exc:
                    assert "sealed existing copy" in str(exc)
                    return None

        with ThreadPoolExecutor(2) as workers:
            (winner,) = [
                r for r in workers.map(compete_rotation, range(2)) if r is not None
            ]
        assert (winner.source, winner.matched, winner.inserted) == (2, 0, 2)
        retained = winner.candidate
        assert retained.original == seal and retained.replacement != seal
        assert retained.records == separate and retained.captured == captured
        pg("pg_dump", "-Fc", "-f", "rotated.dump", "hosted_rotated")
        pg("pg_restore", "-e", "-1", "-d", "hosted_rotated_copy", "rotated.dump")
        assert verify_restore(rotated, copy, retained.replacement) == dict(
            owners=2, documents=2, revisions=2
        )
        challenge_rotation(copy, retained)
        change_during_read(
            copy, lambda db: rotate(db, replay=retained, apply=True), rotation=True
        )
        print(
            "Hosted Office rejected changes during preview, staging, rotation and restored replay"
        )
        for engine in (rotated, copy):
            with engine.begin() as db:
                replayed = rotate(db, apply=True, replay=retained)
                assert (replayed.source, replayed.matched, replayed.inserted) == (
                    2,
                    2,
                    0,
                )
                assert replayed.candidate == retained and db.scalar(total) == 2
        reopened = VersionStore(
            table,
            lambda s: new.encrypt(s.encode()).decode(),
            lambda s: new.decrypt(s.encode()).decode(),
        )
        with Session(copy) as db:
            for index, item in enumerate(owners):
                request = Revision(
                    address=item.address,
                    scope=item.scope(),
                    document=document,
                    kind="pptx",
                    revision=1,
                )
                assert reopened.read(db, item.scope(), request)["pages"][0][
                    "text"
                ] == str(index)
        # Simulate the first save after recovery and a lost reply. A replay of
        # the older migration must never replace newer work.
        edit = Snapshot(
            address=first.address,
            scope=first.scope(),
            document=document,
            kind="pptx",
            previous=1,
            title="Recovered",
            pages=[dict(title="Page", text="Edited", cells={})],
        )
        with Session(copy) as db:
            assert reopened.write(db, first.scope(), edit)["revision"] == 2
        with Session(copy) as db:
            assert reopened.write(db, first.scope(), edit)["revision"] == 2
            for subject, change, status in (
                (second, edit, 403),
                (first, edit.model_copy(update={"title": "Stale"}), 409),
            ):
                try:
                    reopened.write(db, subject.scope(), change)
                except HTTPException as exc:
                    assert exc.status_code == status
                else:
                    raise AssertionError("Unexpected write after restore")
                db.rollback()
        with copy.begin() as db:
            reject(lambda: rotate(db, apply=True, replay=retained))
            assert db.scalar(total) == 3
        with Session(copy) as db:
            for item, revision, content in (
                (first, 1, "0"),
                (first, 2, "Edited"),
                (second, 1, "1"),
            ):
                request = Revision(
                    address=item.address,
                    scope=item.scope(),
                    document=document,
                    kind="pptx",
                    revision=revision,
                )
                assert (
                    reopened.read(db, item.scope(), request)["pages"][0]["text"]
                    == content
                )
        rotated.dispose()
        copy.dispose()
        print(
            "Hosted Office rotation passed two tenants, pre-decode authority checks, race, rollback, restore, exact replay and isolated edits"
        )
        # Creation evidence is checked separately from today's membership.
        # The first tenant has distinct domain and mailbox creators.
        approvals = (
            CreationV3(proof, uuid4(), uuid4(), "nameserver"),
            CreationV3(records[1], uuid4(), uuid4(), "txt"),
        )
        with authority.begin() as db:
            db.execute(text(CREATION_SCHEMA))
            for approval, item, parent, method in (
                (approvals[0], first, dns.user, "nameserver"),
                (approvals[1], second, second.creator, "txt"),
            ):
                create_event(
                    db,
                    approval.domain_event,
                    item.tenant,
                    parent,
                    "domain",
                    item.domain,
                    dict(
                        ascii_name=item.address.split("@")[1],
                        verification_method=method,
                    ),
                    approval.authority.domain_created,
                )
                create_event(
                    db,
                    approval.mailbox_event,
                    item.tenant,
                    item.creator,
                    "mailbox",
                    item.mailbox,
                    dict(
                        address=item.address, storage_type="internal", mail_node_id=None
                    ),
                    approval.mailbox_created,
                )
        audited = fresh("hosted_audited")
        audited_copy = fresh("hosted_audited_copy")
        table.create(audited)
        calls.clear()
        event_id = approvals[0].domain_event
        update_creator = text(
            "UPDATE audit_logs SET actor_user_id=:actor WHERE id=:key"
        )
        with audited.begin() as db:
            for evidence in (
                separate,
                (approvals[0], records[1]),
                (replace(approvals[0], domain_event=uuid4()), approvals[1]),
                (replace(approvals[0], verification_method="txt"), approvals[1]),
                (
                    replace(approvals[0], mailbox_event=approvals[1].mailbox_event),
                    approvals[1],
                ),
            ):
                reject(lambda: strict(db, evidence))
            assert not calls and db.scalar(total) == 0

        change_during_copy(
            audited,
            lambda db: strict(db, approvals),
            authority,
            update_creator.bindparams(key=event_id, actor=first.creator),
            update_creator.bindparams(key=event_id, actor=dns.user),
        )
        with audited.begin() as db:
            assert strict(db, approvals, apply=False)["inserted"] == 0
            assert strict(db, approvals)["inserted"] == 2
        pg("pg_dump", "-Fc", "-f", "audited.dump", "hosted_audited")
        pg("pg_restore", "-e", "-1", "-d", "hosted_audited_copy", "audited.dump")
        assert verify_restore(source, audited_copy, seal) == dict(
            owners=2, documents=2, revisions=2
        )
        with audited_copy.begin() as db:
            assert strict(db, approvals) == dict(source=2, matched=2, inserted=0)
            calls.clear()
            # Preserve the original rows. Each mutation is only on the
            # disposable projection, never on the encrypted store.
            audit_table = Table("audit_logs", MetaData(), autoload_with=authority)
            pick = audit_table.c.id == approvals[0].mailbox_event
            with authority.connect() as projection:
                event = projection.execute(select(audit_table).where(pick)).one()
            for field, value in (
                ("actor_user_id", dns.user),
                ("tenant_id", second.tenant),
                ("created_at", event.created_at + timedelta(seconds=1)),
                ("metadata_json", "{}"),
                ("resource_type", "domain"),
                ("resource_id", str(second.mailbox)),
                ("action", "mailbox.update"),
            ):
                change = audit_table.update().where(pick)
                with authority.begin() as projection:
                    assert (
                        projection.execute(change.values({field: value})).rowcount == 1
                    )
                reject(lambda: strict(db, approvals))
                assert not calls and db.scalar(total) == 2
                with authority.begin() as projection:
                    assert (
                        projection.execute(
                            change.values({field: getattr(event, field)})
                        ).rowcount
                        == 1
                    )
            assert strict(db, approvals)["matched"] == 2
        with audited.begin() as db:
            reject(lambda: rotate(db, approvals, apply=True, replay=retained))
        rotation_test = fresh("hosted_audited_rotation")
        table.create(rotation_test)
        with rotation_test.begin() as db:
            changed = rotate(db, approvals, apply=True)
            assert changed.inserted == 2 and changed.candidate.records == approvals
            assert rotate(db, approvals, replay=changed.candidate).matched == 2
            db.rollback()
        with rotation_test.connect() as db:
            assert db.scalar(total) == 0
        for engine in (rotation_test, audited, audited_copy):
            engine.dispose()
        print(
            "Office creation v3 passed split creators, event drift, replay, restore and rotation"
        )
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
