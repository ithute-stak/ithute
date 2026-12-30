"""Run python -m scripts.independence.test_maildir_seed on disposable stores only."""

from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from email import policy
from email.message import EmailMessage
from email.parser import BytesParser
from hashlib import sha256
from pathlib import Path
from threading import Barrier
from uuid import uuid4


def run():
    if not __debug__:
        raise RuntimeError("Assertions required")
    from cryptography.fernet import Fernet
    from sqlalchemy import text
    from ithute_imail.standalone.maildir_recovery import OwnerV1, FileV1, MaildirV1
    from ithute_imail.standalone.runtime import MailboxArchive
    from .maildir_seed import rehearsal, ApprovalV1
    from .rehearse import disposable
    from .test_customer_profile_seed import reject

    owner = OwnerV1(uuid4(), uuid4(), uuid4(), uuid4())
    proof = ApprovalV1(
        owner.tenant,
        owner.domain,
        owner.creator,
        owner.mailbox,
        "owner@example.invalid",
        uuid4(),
    )
    codec = MailboxArchive(Fernet.generate_key())
    raw = EmailMessage(policy=policy.SMTP)
    raw.set_content("Disposable body")
    payload = bytes(range(256)) * 512
    raw.add_attachment(
        payload, maintype="application", subtype="octet-stream", filename="test.bin"
    )
    data = {"dovecot-uidlist": b"3 V731 N2\n1 :a\n", "cur/a:2,S": raw.as_bytes()}
    files = tuple(
        FileV1(key, len(value), 1700000000000000000, sha256(value).digest())
        for key, value in data.items()
    )
    manifest = MaildirV1(owner, proof.capture, ("",), files)
    entries = [(f.name, codec.seal(manifest.identity(f), data[f.name])) for f in files]

    def forbidden():
        raise AssertionError("Accessed encrypted content before ownership validation")
        yield

    with disposable() as (fresh, _):
        source, target = fresh("maildir_origin"), fresh("maildir_destination")
        for engine in (source, target):
            with engine.begin() as db:
                db.execute(text("""
                    CREATE TABLE mailboxes(
                        id uuid PRIMARY KEY, tenant_id uuid NOT NULL, domain_id uuid NOT NULL,
                        created_by_user_id uuid NOT NULL, local_part varchar(64) NOT NULL,
                        address varchar(320) NOT NULL UNIQUE, status text NOT NULL,
                        storage_type text NOT NULL, UNIQUE(domain_id,local_part))
                """))
                db.execute(
                    text("""
                    INSERT INTO mailboxes VALUES
                    (:box,:tenant,:domain,:creator,'owner',:address,'active','internal')
                """),
                    dict(
                        box=proof.mailbox,
                        tenant=proof.tenant,
                        domain=proof.domain,
                        creator=proof.creator,
                        address=proof.address,
                    ),
                )

        def denied(left, right, review=proof):
            with rehearsal(manifest, review, left, right) as (_, stage):
                stage(codec, forbidden(), apply=True)

        for item in ("tenant", "domain", "mailbox", "creator", "capture"):
            reject(lambda: denied(source, target, replace(proof, **{item: uuid4()})))
        reject(lambda: denied(source, source))
        reject(
            lambda: denied(
                source, target, replace(proof, address="other@example.invalid")
            )
        )
        reject(
            lambda: denied(
                source, target.execution_options(isolation_level="AUTOCOMMIT")
            )
        )

        with rehearsal(manifest, proof, source, target) as (home, stage):
            root = Path(home) / "Maildir"
            assert stage(codec, entries) == dict(
                files=2, messages=1, matched=0, inserted=0
            )
            reject(lambda: stage(codec, entries[:1], apply=True))
            assert not root.exists()

            def challenge():
                for engine in (source, target):
                    for change, undo in (
                        (
                            "UPDATE mailboxes SET tenant_id=gen_random_uuid()",
                            "UPDATE mailboxes SET tenant_id=:tenant",
                        ),
                        (
                            "UPDATE mailboxes SET status='suspended'",
                            "UPDATE mailboxes SET status='active'",
                        ),
                        (
                            "UPDATE mailboxes SET storage_type='external'",
                            "UPDATE mailboxes SET storage_type='internal'",
                        ),
                        (
                            "ALTER TABLE mailboxes ENABLE ROW LEVEL SECURITY",
                            "ALTER TABLE mailboxes DISABLE ROW LEVEL SECURITY",
                        ),
                        (
                            "ALTER TABLE mailboxes ADD COLUMN unexpected text",
                            "ALTER TABLE mailboxes DROP COLUMN unexpected",
                        ),
                    ):
                        with engine.begin() as db:
                            db.execute(text(change))
                        for write in (False, True):
                            reject(lambda: stage(codec, forbidden(), apply=write))
                        with engine.begin() as db:
                            db.execute(text(undo), dict(tenant=proof.tenant))

            challenge()
            gate = Barrier(2, timeout=15)

            def attempt(_):
                gate.wait()
                return stage(codec, entries, apply=True)["inserted"]

            with ThreadPoolExecutor(2) as workers:
                assert sorted(workers.map(attempt, range(2))) == [0, 2]
            challenge()
            assert stage(codec, entries, apply=True)["matched"] == 2
            parsed = BytesParser(policy=policy.default).parsebytes(
                (root / "cur/a:2,S").read_bytes()
            )
            assert parsed.get_body().get_content().strip() == "Disposable body"
            (part,) = parsed.iter_attachments()
            assert part.get_payload(decode=True) == payload
        assert not Path(home).exists()
        source.dispose()
        target.dispose()
    print("Maildir v1 passed owner drift, replay, race, rollback, content and cleanup")


if __name__ == "__main__":
    run()
