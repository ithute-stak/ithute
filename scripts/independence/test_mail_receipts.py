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


def run():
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
        checked.append(delivery.sender.relay is not None)

    with disposable() as (fresh, pg):
        source = fresh("imail_tmp")
        recovered = fresh("recovered_imail")
        alternate = fresh("signed_imail")
        isolated = sessionmaker(alternate)
        try:
            reopen = seed_mail(source, check_approval=check)
            before = snapshot(source)
            pg("pg_dump", "-Fc", "-f", "mail.dump", "imail_tmp")
            pg("pg_restore", "-e", "-1", "-d", "recovered_imail", "mail.dump")
            pg("pg_restore", "-e", "-1", "-d", "signed_imail", "mail.dump")
            assert snapshot(alternate) == snapshot(recovered) == before
            reopen(recovered)
            assert sorted(checked) == [False, True]
        finally:
            source.dispose()
            recovered.dispose()
            alternate.dispose()
    print(
        "Hosted and relay approvals passed signature, expiry rollback, scope, race and committed replay checks"
    )


if __name__ == "__main__":
    run()
