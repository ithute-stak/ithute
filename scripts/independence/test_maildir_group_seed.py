"""Run explicitly with synthetic iMail content and three private projections."""

from base64 import b64encode
from concurrent.futures import ThreadPoolExecutor
import os
from dataclasses import replace
from datetime import datetime, timedelta, timezone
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
    from ithute_imail.standalone.maildir_recovery import FileV1, MaildirV1, OwnerV1
    from ithute_imail.standalone.runtime import MailboxArchive
    from .mailbox_authority import AuthorityV1, CreationV3, HostedOwnerV1
    from .mailbox_fixtures import (
        AUTHORITY_SCHEMA,
        CREATION_SCHEMA,
        DIRECTORY_SCHEMA,
        create_event,
    )
    from .maildir_seed import ApprovalV1
    from .maildir_group_seed import ArchiveV1, ReviewV1, rehearsal
    from .rehearse import disposable
    from .test_customer_profile_seed import reject

    tenant, domain, creator, membership = (uuid4() for _ in range(4))
    start = datetime(2023, 1, 1, tzinfo=timezone.utc)
    times = tuple(start + timedelta(days=i) for i in range(6))
    captured = start + timedelta(days=365)
    records, approvals, manifests, batches = [], [], [], []
    attachments = {}
    for index, name in enumerate(("first", "second")):
        key = uuid4()
        owner = HostedOwnerV1(key, tenant, domain, creator, name + "@example.invalid")
        records.append(AuthorityV1(owner, membership, *times))
        approval = ApprovalV1(tenant, domain, creator, key, owner.address, uuid4())
        approvals.append(approval)
        codec = MailboxArchive(Fernet.generate_key())
        data = {}
        # The same relative names in different homes must remain independent.
        for prefix in ("", ".Orders/"):
            data[prefix + "dovecot-uidlist"] = b"3 V732 N2\n1 :same\n"
            path = prefix + "cur/same:2,S"
            msg = EmailMessage(policy=policy.SMTP)
            msg.set_content("Body " + name)
            msg.add_alternative("<p>" + name + "</p>", subtype="html")
            payload = bytes([index]) + prefix.encode() + bytes(range(256)) * 1024
            msg.add_attachment(
                payload,
                maintype="application",
                subtype="octet-stream",
                filename="private.bin",
            )
            attachments[key, path] = payload
            data[path] = msg.as_bytes()
        files = tuple(
            FileV1(k, len(v), 1700000000000000000, sha256(v).digest())
            for k, v in data.items()
        )
        manifest = MaildirV1(
            OwnerV1(tenant, domain, creator, key),
            approval.capture,
            ("", ".Orders"),
            files,
        )
        manifests.append(manifest)
        batches.append(
            ArchiveV1(
                key,
                codec,
                tuple(
                    (item.name, codec.seal(manifest.identity(item), data[item.name]))
                    for item in files
                ),
            )
        )

    evidence = ReviewV1(
        tenant, captured, tuple(approvals), tuple(manifests), tuple(records)
    )
    one, two = batches
    inputs = tuple(batches)

    def forbidden():
        raise AssertionError("Read encrypted content before owner validation")
        yield

    with disposable() as (fresh, _):
        before, after, authority = [
            fresh("maildir_group_" + x) for x in ("before", "after", "authority")
        ]
        for engine in (before, after):
            with engine.begin() as db:
                db.execute(text(DIRECTORY_SCHEMA))
                for a in approvals:
                    db.execute(
                        text(
                            """INSERT INTO mailboxes VALUES
                       (:id,:tenant,:domain,:creator,:local,:address,'active','internal')"""
                        ),
                        dict(
                            id=a.mailbox,
                            tenant=tenant,
                            domain=domain,
                            creator=creator,
                            local=a.address.split("@")[0],
                            address=a.address,
                        ),
                    )
        with authority.begin() as db:
            db.execute(text(AUTHORITY_SCHEMA))
            params = dict(
                creator=creator,
                tenant=tenant,
                domain=domain,
                membership=membership,
                approved=times[0],
                created=times[1],
                joined=times[2],
                registered=times[3],
                verified=times[4],
            )
            for query in (
                "INSERT INTO tenants VALUES (:tenant,'active',:approved,NULL)",
                "INSERT INTO users VALUES (:creator,true,:created)",
                "INSERT INTO tenant_memberships VALUES (:membership,:tenant,:creator,'tenant_admin','active',:joined)",
                "INSERT INTO domains VALUES (:domain,:tenant,:creator,'example.invalid','verified',true,:registered,:verified)",
            ):
                db.execute(text(query), params)
            for a in approvals:
                db.execute(
                    text(
                        "INSERT INTO mailboxes VALUES (:id,:tenant,:domain,:creator,:address,:time)"
                    ),
                    dict(**params, id=a.mailbox, address=a.address, time=times[5]),
                )

        def denied(review, target=after):
            with rehearsal(review, before, target, authority) as stage:
                stage(
                    tuple(replace(item, entries=forbidden()) for item in inputs),
                    apply=True,
                )

        for invalid in (
            replace(evidence, tenant=uuid4()),
            replace(evidence, captured=times[4]),
            replace(
                evidence, captured=datetime.fromtimestamp(1699999999, tz=timezone.utc)
            ),
            replace(evidence, records=(records[0], records[0])),
            replace(evidence, approvals=tuple(approvals[:1])),
            replace(evidence, inventories=(manifests[1], manifests[1])),
            replace(
                evidence,
                records=(
                    records[0],
                    replace(
                        records[1], owner=replace(records[1].owner, tenant=uuid4())
                    ),
                ),
            ),
            replace(
                evidence,
                approvals=(approvals[0], replace(approvals[1], capture=uuid4())),
            ),
        ):
            reject(lambda: denied(invalid))
        reject(lambda: denied(evidence, before))
        exact = replace(
            evidence, captured=datetime.fromtimestamp(1700000000, tz=timezone.utc)
        )
        exact.check()
        changed = replace(manifests[1].files[0], modified_ns=1700000000000000001)
        later = replace(manifests[1], files=(changed, *manifests[1].files[1:]))
        reject(lambda: denied(replace(exact, inventories=(manifests[0], later))))

        def execute(store, query):
            with store.begin() as db:
                db.execute(text(query))

        for change, undo in (
            ("UPDATE users SET is_active=false", "UPDATE users SET is_active=true"),
            (
                "UPDATE domains SET mail_enabled=false",
                "UPDATE domains SET mail_enabled=true",
            ),
            (
                "UPDATE tenant_memberships SET role='member'",
                "UPDATE tenant_memberships SET role='tenant_admin'",
            ),
            (
                "ALTER TABLE domains ENABLE ROW LEVEL SECURITY",
                "ALTER TABLE domains DISABLE ROW LEVEL SECURITY",
            ),
        ):
            execute(authority, change)
            reject(lambda: denied(evidence))
            execute(authority, undo)

        with rehearsal(evidence, before, after, authority) as stage:
            preview, homes = stage(inputs)
            assert not homes and preview == dict(
                mailboxes=2, messages=4, files=8, matched=0, inserted=0
            )
            reject(lambda: stage((one, one), apply=True))
            reject(lambda: stage((one,), apply=True))
            reject(
                lambda: stage(
                    (one, replace(two, entries=one.entries, codec=one.codec)),
                    apply=True,
                )
            )
            reject(
                lambda: stage((one, replace(two, entries=two.entries[:-1])), apply=True)
            )

            def drift():
                yield from two.entries
                execute(
                    after,
                    "UPDATE mailboxes SET status='suspended' WHERE local_part='second'",
                )

            reject(lambda: stage((one, replace(two, entries=drift())), apply=True))
            execute(after, "UPDATE mailboxes SET status='active'")
            assert stage(inputs)[0] == preview
            gate = Barrier(2, timeout=15)

            def compete(_):
                gate.wait()
                return stage(inputs[::-1], apply=True)

            with ThreadPoolExecutor(max_workers=2) as pool:
                results = list(pool.map(compete, range(2)))
            assert sorted(
                (counts["inserted"], counts["matched"]) for counts, _ in results
            ) == [(0, 8), (8, 0)]
            homes = results[0][1]
            assert homes == results[1][1] and len(set(homes.values())) == 2
            for (key, path), payload in attachments.items():
                message = BytesParser(policy=policy.default).parsebytes(
                    (Path(homes[key]) / "Maildir" / path).read_bytes()
                )
                name = "first" if key == one.mailbox else "second"
                assert (
                    message.get_body(("plain",)).get_content().strip() == "Body " + name
                )
                assert (
                    message.get_body(("html",)).get_content().strip()
                    == "<p>" + name + "</p>"
                )
                (part,) = message.iter_attachments()
                assert part.get_payload(decode=True) == payload
            execute(authority, "UPDATE tenants SET status='suspended'")
            reject(lambda: stage(inputs, apply=True))
            execute(authority, "UPDATE tenants SET status='active'")
            assert stage(inputs)[0]["matched"] == 8
            assert not stage(inputs)[1]
            earlier = Path(homes[one.mailbox]) / "Maildir" / "cur" / "same:2,S"

            # Keep size and mtime intact so detection depends on the retained content.
            original = earlier.read_bytes()
            timestamp = earlier.stat().st_mtime_ns
            block = b64encode(attachments[one.mailbox, "cur/same:2,S"][:57])
            conflict = original.replace(block, b"Z" + block[1:], 1)
            assert conflict != original and len(conflict) == len(original)

            def tamper():
                yield from two.entries
                earlier.write_bytes(conflict)
                os.utime(earlier, ns=(timestamp, timestamp))

            reject(lambda: stage((one, replace(two, entries=tamper())), apply=True))
            assert earlier.read_bytes() == conflict
            assert earlier.stat().st_mtime_ns == timestamp
        assert all(not Path(path).exists() for path in homes.values())
        reject(lambda: stage(inputs, apply=True))
        # One domain event serves two mailboxes. Pin each original audit UUID
        # separately and reject a partial approval before opening either archive.
        domain_event = uuid4()
        records_v3 = tuple(
            CreationV3(record, domain_event, uuid4(), "txt") for record in records
        )
        reviewed = replace(evidence, records=records_v3)
        reject(lambda: denied(reviewed))
        with authority.begin() as db:
            db.execute(text(CREATION_SCHEMA))
            create_event(
                db,
                domain_event,
                tenant,
                creator,
                "domain",
                domain,
                dict(ascii_name="example.invalid", verification_method="txt"),
                times[3],
            )
            for a, record in zip(approvals, records_v3, strict=True):
                create_event(
                    db,
                    record.mailbox_event,
                    tenant,
                    creator,
                    "mailbox",
                    a.mailbox,
                    dict(address=a.address, mail_node_id=None, storage_type="internal"),
                    times[5],
                )

        left, right = records_v3
        reject(lambda: denied(evidence))
        for partial in (
            (left, records[1]),
            (left, replace(right, domain_event=uuid4())),
            (left, replace(right, mailbox_event=left.mailbox_event)),
            (left, replace(right, verification_method="nameserver")),
            (left, replace(right, mailbox_event=domain_event)),
            (left, replace(right, verification_method="unexpected")),
        ):
            reject(lambda: denied(replace(reviewed, records=partial)))

        def actor_drift(actor):
            with authority.begin() as db:
                assert (
                    db.execute(
                        text(
                            "UPDATE audit_logs SET actor_user_id=:actor WHERE id=:event"
                        ),
                        dict(actor=actor, event=right.mailbox_event),
                    ).rowcount
                    == 1
                )

        with rehearsal(reviewed, before, after, authority) as stage:

            def lost_authority():
                yield from two.entries
                actor_drift(uuid4())

            reject(
                lambda: stage((one, replace(two, entries=lost_authority())), apply=True)
            )
            actor_drift(creator)
            counts, recovered = stage(inputs, apply=True)
            assert counts == dict(
                mailboxes=2, messages=4, files=8, matched=0, inserted=8
            )
            assert set(recovered) == {one.mailbox, two.mailbox}
            actor_drift(uuid4())
            reject(lambda: stage(inputs, apply=True))
            actor_drift(creator)
            assert stage(inputs, apply=True)[0]["matched"] == 8
        assert all(not Path(path).exists() for path in recovered.values())
        # A duplicate original action under a fresh ID cannot be ignored, even
        # when the rest of the source is identical to the approved projection.
        with authority.begin() as db:
            create_event(
                db,
                uuid4(),
                tenant,
                creator,
                "domain",
                domain,
                dict(ascii_name="example.invalid", verification_method="txt"),
                times[3],
            )
        reject(lambda: denied(reviewed))
        print(
            "iMail creation v3 verified one domain and two mailbox events, drift and replay"
        )
        for engine in before, after, authority:
            engine.dispose()
    print(
        "Two Maildirs, four multipart messages and eight files passed authority, rollback, race, drift and replay checks"
    )


if __name__ == "__main__":
    run()
