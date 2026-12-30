"""Run explicitly with python -m scripts.independence.test_office_seed."""

from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from secrets import token_hex
from uuid import uuid4


def run():
    if not __debug__:
        raise RuntimeError("Assertions required")
    from cryptography.fernet import Fernet
    from sqlalchemy import MetaData, func, select, text
    from sqlalchemy.orm import Session
    from ithute_office.cloud.models import Revision, Snapshot
    from ithute_office.cloud.recovery import (
        LibraryV1,
        SealedLibraryV1,
        frozen_library,
        history_digest,
        verify_restore,
    )
    from ithute_office.cloud.store import VersionStore, register_versions
    from .office_seed import stage
    from .rehearse import disposable
    from .test_customer_profile_seed import reject

    table = register_versions(MetaData())
    codec = Fernet(Fernet.generate_key())

    def decrypt(value):
        return codec.decrypt(value.encode()).decode()

    store = VersionStore(table, lambda s: codec.encrypt(s.encode()).decode(), decrypt)
    owner, other, document = token_hex(32), token_hex(32), uuid4().hex
    bindings = (
        (owner, owner, "first@example.invalid"),
        (other, other, "second@example.invalid"),
    )
    approval = LibraryV1(((owner, document, "docx", 7), (other, document, "xlsx", 1)))
    with disposable() as (fresh, pg):
        source, target, restored = [
            fresh("office_" + n) for n in ("extract", "staged", "copy")
        ]
        table.create(source)
        table.create(target)
        with Session(source) as db:
            for (scope, key, kind, head), (_, _, address) in zip(
                approval.heads, bindings, strict=True
            ):
                for previous in range(head):
                    request = Snapshot(
                        address=address,
                        scope=scope,
                        document=key,
                        kind=kind,
                        title="Fixture",
                        previous=previous,
                        pages=[
                            dict(
                                title="Sheet",
                                text="" if kind == "xlsx" else str(previous),
                                cells={"A1": "Private"} if kind == "xlsx" else {},
                            )
                        ],
                    )
                    assert store.write(db, scope, request)["revision"] == previous + 1

        # Model a separately retained digest captured before the incident.
        with frozen_library(source) as (_, rows):
            seal = SealedLibraryV1(approval, history_digest(approval, rows))

        def apply(db, manifest=approval, reviewed=bindings, reader=decrypt):
            return stage(db, source, manifest, reviewed, reader, apply=True)

        total = select(func.count()).select_from(table)
        # Reject invalid transaction modes before exposing any ciphertext to the codec.
        calls = []

        def watched(value):
            calls.append(True)
            return decrypt(value)

        for mode in ("REPEATABLE READ", "SERIALIZABLE", "AUTOCOMMIT"):
            with target.execution_options(isolation_level=mode).begin() as db:
                for write in (False, True):
                    reject(
                        lambda: stage(db, source, seal, bindings, watched, apply=write)
                    )
        with target.begin() as db:
            unlocked = source.execution_options(isolation_level="AUTOCOMMIT")
            reject(lambda: stage(db, unlocked, seal, bindings, watched, apply=True))
            assert not calls and db.scalar(total) == 0
        with source.begin() as db:
            reject(lambda: apply(db))
        for change in (
            "ALTER TABLE imail_office_versions ENABLE ROW LEVEL SECURITY",
            "ALTER TABLE imail_office_versions ADD COLUMN extra text",
            "ALTER TABLE imail_office_versions DROP CONSTRAINT imail_office_versions_pkey",
            "CREATE TABLE unrelated (id int primary key)",
        ):
            with target.begin() as db:
                db.execute(text(change))
                reject(lambda: apply(db))
                assert db.scalar(total) == 0
                db.rollback()
        with target.begin() as db:
            db.execute(text("SET LOCAL lock_timeout = '2s'"))
            assert stage(db, source, approval, bindings, decrypt) == dict(
                source=6, matched=0, inserted=0
            )
            assert db.scalar(text("SHOW lock_timeout")) == "2s"
            for review in (
                (),
                bindings[:1],
                bindings * 2,
                ((owner, other, bindings[0][2]), bindings[1]),
            ):
                reject(lambda: apply(db, reviewed=review))
            reject(
                lambda: apply(
                    db,
                    reader=lambda s: Fernet(Fernet.generate_key()).decrypt(s.encode()),
                )
            )
            # The final expected revision differs after earlier inserts. The
            # entire savepoint must roll back, including those valid inserts.
            ordered = sorted(approval.heads)
            a, b, c, n = ordered[-1]
            bad = LibraryV1((ordered[0], (a, b, c, n + 1)))
            reject(lambda: apply(db, manifest=bad))
            assert db.scalar(total) == 0
            assert db.scalar(text("SHOW lock_timeout")) == "2s"
            assert apply(db) == dict(source=6, matched=0, inserted=6)
            assert db.scalar(text("SHOW lock_timeout")) == "2s"
            db.rollback()
        with target.begin() as db:
            assert stage(db, source, seal, bindings, decrypt) == dict(
                source=6, matched=0, inserted=0
            )
            assert db.scalar(total) == 0
        gate = Barrier(2)

        def concurrent(_):
            with target.begin() as db:
                gate.wait(timeout=10)
                return apply(db, seal)["inserted"]

        with ThreadPoolExecutor(2) as workers:
            assert sorted(workers.map(concurrent, range(2))) == [0, 6]
        with target.begin() as db:
            db.execute(
                table.update().where(table.c.owner == owner).values(title="changed")
            )
            reject(lambda: apply(db))
            assert db.scalar(total) == 6
            db.rollback()

        pg("pg_dump", "-Fc", "-f", "library.dump", "office_staged")
        pg("pg_restore", "-e", "-1", "-d", "office_copy", "library.dump")
        for engine in (target, restored):
            assert verify_restore(source, engine, approval) == dict(
                owners=2, documents=2, revisions=6
            )
            assert verify_restore(source, engine, seal) == dict(
                owners=2, documents=2, revisions=6
            )
            with engine.begin() as db:
                assert apply(db) == dict(source=6, matched=6, inserted=0)
                assert apply(db, seal) == dict(source=6, matched=6, inserted=0)
            with Session(engine) as db:
                for scope, key, rev, kind in approval.retained():
                    address = next(entry[2] for entry in bindings if entry[0] == scope)
                    result = store.read(
                        db,
                        scope,
                        Revision(
                            address=address,
                            scope=scope,
                            document=key,
                            revision=rev,
                            kind=kind,
                        ),
                    )
                    (page,) = result["pages"]
                    if kind == "xlsx":
                        assert page["cells"] == {"A1": "Private"}
                    else:
                        assert page["text"] == str(rev - 1)
        # Replace one revision with valid ciphertext from the other owner
        # in both disposable snapshots. Identity and shape still match.
        with source.begin() as db:
            foreign = db.execute(
                select(table.c.title, table.c.payload).where(table.c.owner == other)
            ).one()
        altered = (
            table.update()
            .where(table.c.owner == owner, table.c.revision == 7)
            .values(title=foreign.title, payload=foreign.payload)
        )
        # A concurrent change after validation must not enter the second pass.
        with frozen_library(source, seal=seal) as (_, checked):
            with source.begin() as db:
                assert db.execute(altered).rowcount == 1
            assert history_digest(approval, checked) == seal.digest
        with restored.begin() as db:
            assert db.execute(altered).rowcount == 1
        assert verify_restore(source, restored, approval)["revisions"] == 6
        reject(lambda: verify_restore(source, restored, seal))
        reject(lambda: verify_restore(source, target, seal))
        with restored.begin() as db:
            calls = []

            def observe(value):
                calls.append(True)
                return decrypt(value)

            reject(lambda: apply(db, seal, reader=observe))
            assert not calls and db.scalar(total) == 6
        reject(lambda: verify_restore(target, restored, seal))
        for engine in (source, target, restored):
            engine.dispose()
    print(
        "Office v1 passed two owners, retained history, rollback, concurrency and restore"
    )


if __name__ == "__main__":
    run()
