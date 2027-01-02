"""Exercise offline approvals with fresh keys and the synthetic mail recovery fixture."""

from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from dataclasses import replace
from datetime import datetime, timedelta, timezone
from unittest.mock import patch
from uuid import uuid4


def denied(callback):
    try:
        callback()
    except ValueError:
        return
    raise AssertionError("Invalid mail approval accepted")


def exercise(sessions, newer, delivery, authority):
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
    from ithute_imail.persistence.models import ScheduledMail
    from . import mail_receipts as signed

    secret = Ed25519PrivateKey.generate()
    now = datetime.now(timezone.utc)
    end = now + timedelta(minutes=5)
    receipt = delivery.receipt
    policy = signed.AuthorityV1(
        receipt.tenant,
        uuid4(),
        uuid4(),
        secret.public_key().public_bytes_raw(),
        now - timedelta(minutes=1),
        end,
    )
    signature = secret.sign(signed.approval_bytes(policy, delivery, now, end))
    accepted = signed.ApprovalV1(delivery, now, end, signature)
    assert signed.verify_approval(policy, accepted, now) == delivery
    assert delivery.sender.address not in repr(accepted)
    assert delivery.content.digest not in repr(accepted)
    for invalid in (
        replace(policy, tenant=uuid4()),
        replace(policy, reviewer=uuid4()),
        replace(policy, rehearsal=uuid4()),
        replace(
            policy,
            public_key=Ed25519PrivateKey.generate().public_key().public_bytes_raw(),
        ),
        replace(policy, valid_until=now),
    ):
        denied(
            lambda: signed.reconcile_signed(
                None, None, invalid, accepted, None, apply=True
            )
        )
    for changed in (
        replace(accepted, signature=signature[:-1]),
        replace(accepted, signature=bytes(64)),
        replace(accepted, reviewed_at=now.replace(tzinfo=None)),
        replace(accepted, expires_at=end - timedelta(seconds=1)),
    ):
        denied(
            lambda: signed.reconcile_signed(
                None, None, policy, changed, None, apply=True
            )
        )
    denied(lambda: signed.verify_approval(policy, accepted, end))
    denied(lambda: signed.verify_approval(policy, accepted, now - timedelta(seconds=1)))
    edits = [
        replace(delivery, receipt=replace(receipt, mailbox=uuid4())),
        replace(
            delivery,
            receipt=replace(receipt, sent_at=receipt.sent_at - timedelta(seconds=1)),
        ),
        replace(delivery, receipt=replace(receipt, job=uuid4())),
        replace(
            delivery, sender=replace(delivery.sender, address="changed@example.invalid")
        ),
        replace(delivery, content=replace(delivery.content, digest="0" * 64)),
        replace(delivery, content=replace(delivery.content, lengths=(128, 128))),
    ]
    if delivery.sender.relay:
        edits.append(
            replace(
                delivery,
                sender=replace(
                    delivery.sender,
                    relay=replace(
                        delivery.sender.relay, smtp_host="other.example.invalid"
                    ),
                ),
            )
        )
    for edit in edits:
        denied(
            lambda: signed.reconcile_signed(
                None, None, policy, replace(accepted, delivery=edit), None, apply=True
            )
        )

    with sessions.begin() as db:
        assert (
            signed.reconcile_signed(db, newer, policy, accepted, authority)
            == "would_reconcile"
        )
        verify = signed.verify_approval
        clock = iter([now, end])
        with patch.object(
            signed,
            "verify_approval",
            side_effect=lambda pin, approval, _: verify(pin, approval, next(clock)),
        ) as observed:
            denied(
                lambda: signed.reconcile_signed(
                    db, newer, policy, accepted, authority, apply=True
                )
            )
            assert observed.call_count == 2
        job = db.get(ScheduledMail, receipt.job, populate_existing=True)
        assert job.sent_at is None and job.auth_secret_encrypted
        assert (
            signed.reconcile_signed(db, newer, policy, accepted, authority, apply=True)
            == "reconciled"
        )
        assert (
            signed.reconcile_signed(db, newer, policy, accepted, authority, apply=True)
            == "matched"
        )
        db.rollback()
    return policy, accepted


RECIPIENTS = (
    ["first@example.org", "second@example.org"],
    ["copy@example.org"],
    ["private@example.org"],
)


def check_envelope(sessions, newer, delivery, authority):
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
    from ithute_imail.persistence.models import ScheduledMail
    from . import mail_receipts as signed

    key = Ed25519PrivateKey.generate()
    now = datetime.now(timezone.utc)
    end = now + timedelta(minutes=5)
    receipt = delivery.receipt
    policy = signed.AuthorityV1(
        receipt.tenant,
        uuid4(),
        uuid4(),
        key.public_key().public_bytes_raw(),
        now - timedelta(minutes=1),
        end,
    )
    groups = tuple(
        tuple(signed.RecipientV2(address, "accepted") for address in group)
        for group in RECIPIENTS
    )
    unsigned = signed.EnvelopeV2(delivery, *groups, now, end, b"")

    def sign(packet):
        return replace(
            packet, signature=key.sign(signed.envelope_bytes(policy, packet))
        )

    packet = sign(unsigned)
    assert signed.verify_envelope(policy, packet, now) == RECIPIENTS
    assert "example.org" not in repr(packet) + repr(packet.bcc)
    denied(lambda: signed.verify_approval(policy, packet, now))
    legacy = signed.ApprovalV1(
        delivery, now, end, key.sign(signed.approval_bytes(policy, delivery, now, end))
    )
    signed.verify_approval(policy, legacy, now)
    denied(lambda: signed.verify_envelope(policy, legacy, now))
    denied(lambda: signed.verify_envelope(replace(policy, tenant=uuid4()), packet, now))
    denied(lambda: signed.verify_envelope(policy, packet, end))
    denied(
        lambda: signed.verify_envelope(replace(policy, rehearsal=uuid4()), packet, now)
    )
    denied(lambda: sign(replace(unsigned, to=())))
    for address in (
        "one@example.org,two@example.org",
        "Display <one@example.org>",
        "invalid",
        "a@EXAMPLE.ORG",
    ):
        entry = signed.RecipientV2(address, "accepted")
        denied(lambda: sign(replace(unsigned, to=(entry,))))
    denied(lambda: sign(replace(unsigned, bcc=unsigned.cc)))
    denied(
        lambda: sign(
            replace(
                unsigned,
                bcc=(replace(unsigned.cc[0], address=unsigned.cc[0].address.upper()),),
            )
        )
    )
    denied(
        lambda: signed.verify_envelope(
            policy, replace(packet, cc=packet.bcc, bcc=packet.cc), now
        )
    )

    def reconcile(db, review, *, apply=True):
        return signed.reconcile_envelope(
            db, newer, policy, review, authority, apply=apply
        )

    invalid = [
        sign(replace(unsigned, cc=())),
        sign(replace(unsigned, bcc=())),
        sign(replace(unsigned, to=unsigned.to[:1])),
        sign(replace(unsigned, to=unsigned.to[::-1])),
        sign(replace(unsigned, cc=unsigned.bcc, bcc=unsigned.cc)),
        sign(
            replace(
                unsigned, bcc=(signed.RecipientV2("other@example.org", "accepted"),)
            )
        ),
        sign(
            replace(
                unsigned,
                bcc=unsigned.bcc
                + (signed.RecipientV2("extra@example.org", "accepted"),),
            )
        ),
    ]
    for field in ("to", "cc", "bcc"):
        group = getattr(unsigned, field)
        for state in ("refused", "unknown"):
            entries = (*group[:-1], replace(group[-1], outcome=state))
            invalid.append(sign(replace(unsigned, **{field: entries})))

    with sessions.begin() as db:
        row = db.get(ScheduledMail, receipt.job)
        subject = row.subject
        row.subject = "pending edit"
        denied(lambda: reconcile(db, packet))
        assert row in db.dirty and row.subject == "pending edit"
        db.rollback()

    with sessions.begin() as db:

        def unchanged():
            row = db.get(ScheduledMail, receipt.job, populate_existing=True)
            assert row.status == ("sending" if receipt.account else "queued")
            assert row.sent_at is None and row.auth_secret_encrypted
            assert row.subject == subject

        for bad in invalid:
            denied(lambda: reconcile(db, bad))
            unchanged()
        assert reconcile(db, packet, apply=False) == "would_reconcile"
        unchanged()
        verify = signed.verify_envelope
        clock = iter([now, end])
        with patch.object(
            signed,
            "verify_envelope",
            side_effect=lambda pin, value, _: verify(pin, value, next(clock)),
        ):
            denied(lambda: reconcile(db, packet))
        unchanged()
        assert reconcile(db, packet) == "reconciled"
        db.rollback()
    gate = Barrier(2)

    def commit(_):
        with sessions.begin() as db:
            gate.wait(timeout=15)
            return reconcile(db, packet)

    with ThreadPoolExecutor(2) as pool:
        assert sorted(pool.map(commit, range(2))) == ["matched", "reconciled"]
    with sessions.begin() as db:
        assert reconcile(db, packet) == "matched"
        for bad in invalid:
            denied(lambda: reconcile(db, bad))
        row = db.get(ScheduledMail, receipt.job, populate_existing=True)
        assert row.status == "sent" and row.sent_at == receipt.sent_at
        assert (
            row.auth_secret_encrypted is None
            and (row.to_json, row.cc_json, row.bcc_json) == RECIPIENTS
        )


def _run(recipients):
    if not __debug__:
        raise RuntimeError("Assertions required")
    from ithute_imail.persistence.models import ScheduledMail
    from sqlalchemy.orm import sessionmaker
    from . import mail_receipts as signed
    from .rehearse import disposable, seed_mail, snapshot

    checked = []

    def check(sessions, newer, delivery, authority):
        policy, approval = exercise(sessions, newer, delivery, authority)
        gate = Barrier(2)

        def apply(_):
            with isolated.begin() as db:
                gate.wait(timeout=10)
                return signed.reconcile_signed(
                    db, newer, policy, approval, authority, apply=True
                )

        with ThreadPoolExecutor(2) as workers:
            assert sorted(workers.map(apply, range(2))) == ["matched", "reconciled"]
        with isolated.begin() as db:
            assert (
                signed.reconcile_signed(db, newer, policy, approval, authority)
                == "matched"
            )
            row = db.get(ScheduledMail, delivery.receipt.job)
            assert (
                row.sent_at == delivery.receipt.sent_at
                and row.auth_secret_encrypted is None
            )
            assert row.status == "sent" and len(row.attachments_json) == 1
        if recipients is not None:
            check_envelope(envelopes, newer, delivery, authority)
        checked.append(delivery.sender.relay is not None)

    with disposable() as (fresh, pg):
        source = fresh("imail_tmp")
        recovered = fresh("recovered_imail")
        alternate = fresh("signed_imail")
        if recipients is not None:
            covered = fresh("envelope_imail")
            envelopes = sessionmaker(covered)
        isolated = sessionmaker(alternate)
        try:
            reopen = seed_mail(
                source, check_approval=check, accepted_recipients=recipients
            )
            before = snapshot(source)
            pg("pg_dump", "-Fc", "-f", "mail.dump", "imail_tmp")
            pg("pg_restore", "-e", "-1", "-d", "recovered_imail", "mail.dump")
            pg("pg_restore", "-e", "-1", "-d", "signed_imail", "mail.dump")
            if recipients is not None:
                pg("pg_restore", "-e", "-1", "-d", "envelope_imail", "mail.dump")
                assert snapshot(covered) == before
            assert snapshot(alternate) == snapshot(recovered) == before
            reopen(recovered)
            assert sorted(checked) == [False, True]
        finally:
            source.dispose()
            recovered.dispose()
            alternate.dispose()
            if recipients is not None:
                covered.dispose()


def run():
    _run(None)
    _run(RECIPIENTS)
    print(
        "Hosted and relay envelopes passed complete recipient coverage, rejection, rollback and replay"
    )
    print(
        "Hosted and relay approvals passed signature, expiry rollback, scope, race and committed replay checks"
    )


if __name__ == "__main__":
    run()
