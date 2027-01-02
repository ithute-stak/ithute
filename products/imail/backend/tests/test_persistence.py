"""Run only with two empty, disposable local PostgreSQL databases."""

import os
import unittest
from datetime import UTC, datetime, timedelta
from unittest.mock import patch
from uuid import uuid4

from ithute_imail import HostedConfig, ServiceConfig
from ithute_imail.business.accounting import Entry
from ithute_imail.persistence import business, transfer
from ithute_imail.persistence import models as m
from ithute_imail.persistence.database import MailDatabase, engine_for
from sqlalchemy import inspect, select
from sqlalchemy.exc import IntegrityError


def identity(value):
    return value


SOURCE = os.getenv("IMAIL_TEST_SOURCE_URL")
TARGET = os.getenv("IMAIL_TEST_DATABASE_URL")


@unittest.skipUnless(SOURCE and TARGET, "requires disposable PostgreSQL databases")
class Persistence(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from ithute_imail.persistence.migrations import migrate

        cls.migrate = staticmethod(migrate)
        cls.origin = engine_for(SOURCE)
        # Configure the normal disposable target with the same explicit
        # loader a standalone operator uses. The source represents a different
        # database namespace, not a configured production provider.
        cls.fixture_env = {
            "IMAIL_DATABASE_URL": TARGET,
            "DATABASE_URL": SOURCE,
            "ACCOUNTING_DATABASE_URL": SOURCE,
            "IMAIL_IMAP_HOST": "imap",
            "IMAIL_SMTP_HOST": "smtp",
            "IMAIL_REDIS_URL": "redis://localhost",
            "IMAIL_SESSION_KEY": "test",
        }
        cls.db = MailDatabase(ServiceConfig.from_env(cls.fixture_env))
        cls.addClassCleanup(cls.origin.dispose)
        cls.addClassCleanup(cls.db.close)
        destination = engine_for(TARGET)
        cls.addClassCleanup(destination.dispose)
        for engine in (cls.origin, destination):
            if (
                engine.url.host != "127.0.0.1"
                or not engine.url.database.endswith("_tmp")
                or inspect(engine).get_table_names()
            ):
                raise RuntimeError("Use empty loopback test databases ending in _tmp")
        migrate(TARGET)
        migrate(TARGET)
        migrate(TARGET, rollback_empty=True)
        assert inspect(destination).get_table_names() == ["imail_schema_version"]
        migrate(TARGET)
        m.metadata.create_all(cls.origin)
        (
            cls.tenant,
            cls.other,
            cls.owner,
            cls.peer,
            cls.outside,
            cls.account,
            cls.job,
            cls.doc,
        ) = (uuid4() for _ in range(8))
        now = datetime.now(UTC)
        with cls.origin.begin() as c:
            for name, key, tenant in (
                ("alice", cls.owner, cls.tenant),
                ("bob", cls.peer, cls.tenant),
                ("eve", cls.outside, cls.other),
            ):
                c.execute(
                    m.Mailbox.__table__.insert().values(
                        id=key,
                        tenant_id=tenant,
                        address=name + "@example.test",
                        local_part=name,
                        domain_id=uuid4(),
                        created_by_user_id=uuid4(),
                        password_hash="opaque",
                    )
                )
            c.execute(
                m.ConnectedMailAccount.__table__.insert().values(
                    id=cls.account,
                    tenant_id=cls.tenant,
                    mailbox_id=cls.owner,
                    address="remote@example.test",
                    imap_host="imap",
                    smtp_host="smtp",
                    credential_encrypted="opaque",
                )
            )
            c.execute(
                m.ScheduledMail.__table__.insert().values(
                    id=cls.job,
                    mailbox_id=cls.owner,
                    connected_account_id=cls.account,
                    source_key=str(cls.account),
                    scheduled_at=now,
                    attachments_json=[{"filename": "a.pdf"}],
                )
            )
            c.execute(
                m.documents.insert().values(
                    id=cls.doc,
                    mailbox_id=cls.owner,
                    category="document",
                    revision=1,
                    caption="caption",
                    updated=now,
                    payload="opaque\nvalue",
                )
            )
            c.execute(
                m.receivables.insert().values(
                    id=cls.doc,
                    mailbox_id=cls.owner,
                    reference_key="invoice",
                    revision=1,
                    payload="ledger",
                )
            )
            c.execute(
                m.reviews.insert().values(
                    document=cls.doc, reviewer=cls.peer, revision=1, status="pending"
                )
            )
            c.execute(m.checkout_jobs.insert().values(invoice=cls.doc))
        # Fail after copying at least one table. The transaction must retain nothing.
        export = transfer._export

        def broken(cursor, query, sink=None):
            result = export(cursor, query, sink)
            if sink is None and "scheduled_mail" in query:
                return (result[0], b"mismatch")
            return result

        with patch.object(transfer, "_export", broken):
            try:
                transfer.copy_snapshot(SOURCE, TARGET)
            except RuntimeError as exc:
                if "Verification failed" not in str(exc):
                    raise
            else:
                raise AssertionError("Bad snapshot accepted")
        cls.counts = transfer.copy_snapshot(SOURCE, TARGET)

    def test_explicit_configuration_restart_reopens_only_restored_mail_store(self):
        original = ServiceConfig.from_env(self.fixture_env)
        repeated = ServiceConfig.from_env(dict(self.fixture_env, IMAIL_IMAP_PORT="1993"))
        self.assertEqual(original.database_url, repeated.database_url)
        self.assertEqual(original.mail.webmail_imap_port, 993)
        self.assertEqual(repeated.mail.webmail_imap_port, 1993)
        with self.assertRaisesRegex(ValueError, "separate PostgreSQL database"):
            ServiceConfig.from_env(dict(self.fixture_env, ACCOUNTING_DATABASE_URL=TARGET))

        # Reopen the exact migrated target via a new pool; all reviewed
        # immutable IDs and scopes must still match without any seed or DDL.
        reopened = MailDatabase(repeated)
        self.addCleanup(reopened.close)
        def selection(database):
            with database.sessions() as session:
                owner = session.get(m.Mailbox, self.owner)
                outside = session.get(m.Mailbox, self.outside)
                queued = session.get(m.ScheduledMail, self.job)
                return ((owner.id, owner.tenant_id), (outside.id, outside.tenant_id),
                        (queued.id, queued.mailbox_id, queued.connected_account_id))
        expected = ((self.owner, self.tenant), (self.outside, self.other),
                    (self.job, self.owner, self.account))
        self.assertEqual(selection(self.db), expected)
        self.assertEqual(selection(reopened), expected)
        # The restored job belongs to a connected account, not the hosted
        # mailbox's default stream. Verify both scopes explicitly.
        with reopened.mailbox(self.tenant, self.owner) as repo:
            self.assertIsNone(repo.scheduled(self.job))
        with reopened.mailbox(self.tenant, self.owner, account_id=self.account) as repo:
            job = repo.scheduled(self.job)
            self.assertIsNotNone(job)
            self.assertEqual((job.id, job.mailbox_id, job.connected_account_id),
                             (self.job, self.owner, self.account))
            self.assertEqual(job.attachments_json, [{"filename": "a.pdf"}])
        for tenant, mailbox in ((self.tenant, self.peer), (self.other, self.outside)):
            with reopened.mailbox(tenant, mailbox) as repo:
                self.assertIsNone(repo.scheduled(self.job))
            with self.assertRaises(PermissionError), reopened.mailbox(
                    tenant, mailbox, account_id=self.account):
                self.fail("Foreign connected account accepted after restart")

    def test_restored_queue_acceptance_requires_the_exact_newer_message(self):
        from dataclasses import replace
        from ithute_imail.workers.delivery import Authority
        from ithute_imail.workers.recovery import AcceptanceV1, reconcile_acceptance

        now = datetime.now(UTC)
        receipt = AcceptanceV1(self.tenant, self.owner, self.account, uuid4(), now)
        fields = dict(
            id=receipt.job,
            mailbox_id=self.owner,
            connected_account_id=self.account,
            scheduled_at=now,
            created_at=now,
            source_key=str(self.account),
            to_json=["example@example.invalid"],
            attachments_json=[
                {
                    "filename": "fixture",
                    "content_type": "application/octet-stream",
                    "content_b64": "AAEC",
                }
            ],
            body_text="Synthetic message",
        )
        with self.origin.begin() as connection:
            connection.execute(
                m.ScheduledMail.__table__.insert().values(
                    **fields, status="sent", sent_at=now
                )
            )
        policy = Authority(identity, identity)
        with self.db.sessions() as db, db.begin():
            item = m.ScheduledMail(**fields, status="queued")
            policy.seal(item, db.get(m.Mailbox, self.owner), None)
            db.add(item)
            db.flush()

            def check(value=receipt, apply=True):
                return reconcile_acceptance(db, self.origin, value, policy, apply=apply)

            self.assertEqual(check(apply=False), "would_reconcile")
            self.assertEqual(item.status, "queued")
            for mismatch in (
                replace(receipt, tenant=self.other),
                replace(receipt, account=None),
                replace(receipt, mailbox=self.peer),
                replace(receipt, job=self.job),
            ):
                with self.assertRaises(ValueError):
                    check(mismatch)
            item.attachments_json = []
            with self.assertRaises(ValueError):
                check()
            self.assertEqual(item.status, "queued")
            self.assertIsNotNone(item.auth_secret_encrypted)
            item.attachments_json = fields["attachments_json"]
            db.flush()
            for model, ident, field, changed in (
                (m.Mailbox, self.owner, "created_by_user_id", uuid4()),
                (m.ConnectedMailAccount, self.account, "smtp_host", "other.invalid"),
                (m.ConnectedMailAccount, self.account, "smtp_port", 25251),
            ):
                with db.begin_nested() as trial:
                    setattr(db.get(model, ident), field, changed)
                    db.flush()
                    with self.assertRaises(ValueError):
                        check()
                    self.assertEqual(item.status, "queued")
                    trial.rollback()
            self.assertEqual(check(), "reconciled")
            self.assertEqual(check(), "matched")
            self.assertEqual(item.sent_at, now)
            self.assertIsNone(item.auth_secret_encrypted)
            db.rollback()
        with self.db.sessions() as db:
            self.assertIsNone(db.get(m.ScheduledMail, receipt.job))

    def test_identical_damage_does_not_confirm_a_delivery(self):
        from sqlalchemy.orm import Session
        from ithute_imail.workers.delivery import Authority
        from ithute_imail.workers.inventory import MailScopeV1, checked_queue_inventory
        from ithute_imail.workers.recovery import AcceptanceV1, reconcile_acceptance

        stamp = datetime.now(UTC)
        tenant, owner, domain, creator, job = (uuid4() for _ in range(5))
        scope = MailScopeV1(
            tenant, ((owner, domain, creator),), (), ((job, owner, None),)
        )
        receipt = AcceptanceV1(tenant, owner, None, job, stamp)
        policy = Authority(identity, identity)
        boxes, jobs = m.Mailbox.__table__, m.ScheduledMail.__table__

        def cleanup(engine):
            with engine.begin() as db:
                db.execute(jobs.delete().where(jobs.c.id == job))
                db.execute(boxes.delete().where(boxes.c.id == owner))

        def compare():
            return checked_queue_inventory(
                self.db.engine, self.origin, tenant, before=scope, after=scope
            )

        valid = dict(
            filename="file.bin",
            content_type="application/octet-stream",
            content_b64="AAE=",
        )
        for engine in (self.db.engine, self.origin):
            self.addCleanup(cleanup, engine)
            with engine.begin() as db:
                db.execute(
                    boxes.insert().values(
                        id=owner,
                        tenant_id=tenant,
                        domain_id=domain,
                        address=f"{owner}@example.test",
                        local_part=str(owner),
                        created_by_user_id=creator,
                        password_hash="disabled",
                        created_at=stamp,
                        password_changed_at=stamp,
                    )
                )
                row = m.ScheduledMail(
                    id=job,
                    mailbox_id=owner,
                    created_at=stamp,
                    scheduled_at=stamp,
                    source_key="hosted",
                    to_json=["recipient@example.invalid"],
                    attachments_json=[valid],
                    status="queued",
                )
                with Session(bind=db) as session:
                    if engine is self.origin:
                        row.status, row.sent_at = "sent", stamp
                    else:
                        policy.seal(row, session.get(m.Mailbox, owner), "synthetic")
                    session.add(row)
                    session.commit()

        self.assertEqual(compare(), {"needs_receipt": 1})
        from dataclasses import replace
        from ithute_imail.workers.content import measure_content
        from ithute_imail.workers.inventory import reviewed_queue_inventory
        from ithute_imail.workers.recovery import reconcile_reviewed_acceptance

        # These values come from the original synthetic author, not either database.
        evidence = measure_content(
            tenant,
            dict(
                id=job,
                mailbox_id=owner,
                connected_account_id=None,
                scheduled_at=stamp,
                to_json=["recipient@example.invalid"],
                cc_json=[],
                bcc_json=[],
                subject="",
                body_text="",
                body_html="",
                attachments_json=[valid],
                request_read_receipt=False,
            ),
        )

        def reviewed(prior=(evidence,), later=(evidence,)):
            return reviewed_queue_inventory(
                self.db.engine,
                self.origin,
                tenant,
                before=scope,
                after=scope,
                prior_content=prior,
                later_content=later,
            )

        self.assertEqual(reviewed(), {"needs_receipt": 1})
        from ithute_imail.workers.recovery import (
            DeliveryReviewV1,
            SenderV1,
            reconcile_approved_delivery,
        )

        sender = SenderV1(
            domain, creator, f"{owner}@example.test", stamp, stamp, stamp, None
        )
        from ithute_imail.workers.recovery import (
            JobReviewV1,
            QueueReviewV1,
            verify_queue_reviews,
        )

        entry = JobReviewV1(evidence, sender, "queued")
        old = QueueReviewV1(scope, stamp, (entry,))
        newer = replace(old, jobs=(replace(entry, state="sent", sent_at=stamp),))

        def audit(a=old, b=newer):
            return verify_queue_reviews(self.db.engine, self.origin, tenant, a, b)

        self.assertEqual(audit(), {"needs_receipt": 1})
        self.assertNotIn(sender.address, repr(old))
        for bad in (
            replace(old, jobs=()),
            replace(old, jobs=(entry, entry)),
            replace(old, jobs=(replace(entry, state="sending"),)),
            replace(old, jobs=(replace(entry, sent_at=stamp),)),
            replace(
                old,
                jobs=(
                    replace(
                        entry, sender=replace(sender, address="other@example.invalid")
                    ),
                ),
            ),
            replace(old, captured=stamp.replace(tzinfo=None)),
            replace(old, captured=stamp + timedelta(seconds=1)),
        ):
            with self.assertRaises(ValueError):
                audit(a=bad)
        with self.assertRaisesRegex(ValueError, "Sender differs"):
            audit(
                a=replace(
                    old,
                    jobs=(
                        replace(
                            entry,
                            sender=replace(sender, address="alternate@example.invalid"),
                        ),
                    ),
                )
            )
        with self.assertRaises(ValueError):
            audit(b=old)
        with self.assertRaises(ValueError):
            verify_queue_reviews(
                self.db.engine, self.db.engine.execution_options(), tenant, old, old
            )

        approval = DeliveryReviewV1(receipt, sender, evidence)
        self.assertNotIn(sender.address, repr(approval))
        for engine in (self.origin, self.db.engine):
            with engine.begin() as db:
                db.execute(
                    boxes.update()
                    .where(boxes.c.id == owner)
                    .values(created_by_user_id=uuid4())
                )
            with self.assertRaisesRegex(ValueError, "Unexpected scope relationship"):
                audit()
            with self.db.sessions() as db, db.begin():
                with self.assertRaisesRegex(ValueError, "Sender differs"):
                    reconcile_approved_delivery(
                        db, self.origin, approval, policy, apply=True
                    )
                current = db.get(m.ScheduledMail, job)
                self.assertEqual(current.status, "queued")
                self.assertIsNotNone(current.auth_secret_encrypted)
        for engine in (self.origin, self.db.engine):
            with engine.begin() as db:
                db.execute(
                    boxes.update()
                    .where(boxes.c.id == owner)
                    .values(created_by_user_id=creator)
                )
        with self.db.sessions() as db, db.begin():
            for wrong in (
                replace(approval, sender=None),
                replace(approval, content=replace(evidence, job=uuid4())),
                replace(
                    approval, sender=replace(sender, address="other@example.invalid")
                ),
            ):
                with self.assertRaises(ValueError):
                    reconcile_approved_delivery(
                        db, self.origin, wrong, policy, apply=True
                    )
            self.assertEqual(
                reconcile_approved_delivery(db, self.origin, approval, policy),
                "would_reconcile",
            )
            self.assertEqual(
                reconcile_approved_delivery(
                    db, self.origin, approval, policy, apply=True
                ),
                "reconciled",
            )
            self.assertEqual(
                reconcile_approved_delivery(
                    db, self.origin, approval, policy, apply=True
                ),
                "matched",
            )
            with self.assertRaises(ValueError):
                reconcile_approved_delivery(
                    db,
                    self.origin,
                    replace(approval, sender=replace(sender, creator=uuid4())),
                    policy,
                    apply=True,
                )
            db.rollback()

        # Reconciliation itself must enforce structural checks, even if an
        # earlier inventory was valid. No trigger may run on the status update.
        from sqlalchemy import text

        for change in (
            "ALTER TABLE public.scheduled_mail ENABLE ROW LEVEL SECURITY",
            "CREATE TRIGGER extra BEFORE UPDATE ON public.scheduled_mail FOR EACH ROW EXECUTE FUNCTION suppress_redundant_updates_trigger()",
        ):
            with self.db.sessions() as db, db.begin():
                db.execute(text(change))
                with self.assertRaises(ValueError):
                    reconcile_reviewed_acceptance(
                        db, self.origin, receipt, policy, evidence=evidence, apply=True
                    )
                self.assertEqual(db.get(m.ScheduledMail, job).status, "queued")
                db.rollback()
        for invalid in (
            (),
            [evidence],
            (evidence, evidence),
            (replace(evidence, job=uuid4()),),
            (replace(evidence, lengths=(1,)),),
            (replace(evidence, digest="0" * 64),),
        ):
            with self.assertRaises(ValueError):
                reviewed(prior=invalid)
            with self.assertRaises(ValueError):
                reviewed(later=invalid)
        for change in (
            dict(attachments_json=[valid | dict(content_b64="AA==")]),
            dict(attachments_json=[valid | dict(content_b64="AAI=")]),
            dict(body_text="private change"),
        ):
            for engine in (self.db.engine, self.origin):
                with engine.begin() as db:
                    db.execute(
                        jobs.update()
                        .where(jobs.c.id == job)
                        .values(dict(body_text="", attachments_json=[valid]) | change)
                    )
                with self.assertRaises(ValueError) as failure:
                    reviewed()
                self.assertNotIn("private", str(failure.exception))
            self.assertEqual(compare(), {"needs_receipt": 1})
            with self.db.sessions() as db, db.begin():
                with self.assertRaisesRegex(ValueError, "content evidence"):
                    reconcile_reviewed_acceptance(
                        db, self.origin, receipt, policy, evidence=evidence, apply=True
                    )
                current = db.get(m.ScheduledMail, job)
                self.assertEqual(current.status, "queued")
                self.assertIsNotNone(current.auth_secret_encrypted)
                self.assertIsNone(current.sent_at)
        for engine in (self.db.engine, self.origin):
            with engine.begin() as db:
                db.execute(
                    jobs.update()
                    .where(jobs.c.id == job)
                    .values(body_text="", attachments_json=[valid])
                )
        self.assertEqual(reviewed(), {"needs_receipt": 1})
        with self.db.sessions() as db, db.begin():

            def reconcile(evidence):
                return reconcile_reviewed_acceptance(
                    db, self.origin, receipt, policy, evidence=evidence, apply=True
                )

            with self.assertRaises(ValueError):
                reconcile(None)
            with db.begin_nested() as trial:
                db.get(m.ScheduledMail, job).body_text = "after review"
                db.flush()
                with self.assertRaisesRegex(ValueError, "content evidence"):
                    reconcile(evidence)
                trial.rollback()
            self.assertEqual(reconcile(evidence), "reconciled")
            self.assertEqual(reconcile(evidence), "matched")
            with self.assertRaisesRegex(ValueError, "content evidence"):
                reconcile(replace(evidence, lengths=(3,)))
            db.rollback()
        for attachment in [
            {"filename": "fixture"},
            valid | {"content_b64": "bad!"},
            valid | {"content_b64": "AAE"},
            valid | {"content_b64": "AAF="},
        ]:
            for engine in (self.db.engine, self.origin):
                with engine.begin() as db:
                    db.execute(
                        jobs.update()
                        .where(jobs.c.id == job)
                        .values(attachments_json=[attachment])
                    )
            with self.db.sessions() as db, db.begin():
                with self.assertRaises(ValueError):
                    reconcile_acceptance(db, self.origin, receipt, policy, apply=True)
                current = db.get(m.ScheduledMail, job)
                self.assertEqual(current.status, "queued")
                self.assertIsNone(current.sent_at)
                self.assertIsNotNone(current.auth_secret_encrypted)
            with self.assertRaises(ValueError):
                compare()

    def test_queue_inventory_counts_each_uuid_once_without_disclosing_messages(self):
        from ithute_imail.workers.inventory import queue_inventory

        tenant, owner, peer, domain = (uuid4() for _ in range(4))
        stamp = datetime.now(UTC)
        jobs = [uuid4() for _ in range(10)]
        table = m.ScheduledMail.__table__
        boxes = m.Mailbox.__table__

        def cleanup(engine):
            with engine.begin() as db:
                db.execute(table.delete().where(table.c.id.in_(jobs)))
                db.execute(boxes.delete().where(boxes.c.tenant_id == tenant))

        for current, engine in enumerate((self.db.engine, self.origin)):
            self.addCleanup(cleanup, engine)
            with engine.begin() as db:
                for mailbox in (owner, peer):
                    db.execute(
                        boxes.insert().values(
                            id=mailbox,
                            tenant_id=tenant,
                            domain_id=domain,
                            address=f"{mailbox}@example.test",
                            local_part=str(mailbox),
                            created_by_user_id=owner,
                            password_hash="disabled",
                            password_changed_at=stamp,
                            created_at=stamp,
                        )
                    )
                for i, ident in enumerate(jobs):
                    if i == current:
                        continue
                    item = dict(
                        id=ident,
                        mailbox_id=owner,
                        source_key="hosted",
                        scheduled_at=stamp,
                        created_at=stamp,
                        status="queued",
                        auth_secret_encrypted="opaque",
                        body_text="Private fixture",
                        attachments_json=[{"filename": "a", "part": False}],
                    )
                    if i == 2 and current:
                        item["mailbox_id"] = peer
                    if i == 3 and current:
                        item["attachments_json"] = [{"filename": "a", "part": 0}]
                    if i == 4 and current:
                        item["body_text"] = "Changed"
                    if i == 5 and current:
                        item["status"] = "sending"
                    if i == 6 and current:
                        item.update(
                            status="sent", sent_at=stamp, auth_secret_encrypted=None
                        )
                    if i == 7:
                        item["source_key"] = "hosted:draft:1:2"
                    if i == 8:
                        item["status"] = "sending"
                    db.execute(table.insert().values(**item))

        with self.assertRaises(IntegrityError) as failure:
            with self.db.engine.begin() as db:
                db.execute(
                    table.update()
                    .where(table.c.id == jobs[9])
                    .values(
                        connected_account_id=self.account, source_key=str(self.account)
                    )
                )
        self.assertEqual(failure.exception.orig.sqlstate, "23503")
        expected = dict(
            restore_only=1,
            newer_only=1,
            owner_changed=1,
            content_changed=2,
            state_changed=1,
            needs_receipt=1,
            unsupported=1,
            unresolved_queued=1,
            unresolved_sending=1,
        )
        for _ in range(2):
            self.assertEqual(
                queue_inventory(self.db.engine, self.origin, tenant), expected
            )
        with self.assertRaises(ValueError):
            queue_inventory(self.db.engine, self.origin, uuid4())
        with self.assertRaises(ValueError):
            queue_inventory(self.origin, self.origin, tenant)

    def test_checked_empty_queue_requires_all_mailboxes_and_connections(self):
        from dataclasses import replace
        from ithute_imail.workers.inventory import MailScopeV1, checked_queue_inventory

        tenant, owner, peer, domain, creator, account = (uuid4() for _ in range(6))
        boxes = m.Mailbox.__table__
        links = m.ConnectedMailAccount.__table__
        scope = MailScopeV1(
            tenant,
            ((owner, domain, creator), (peer, domain, creator)),
            ((account, owner),),
            (),
        )

        def cleanup(engine):
            with engine.begin() as db:
                db.execute(links.delete().where(links.c.id == account))
                db.execute(boxes.delete().where(boxes.c.tenant_id == tenant))

        def compare(before=scope, after=scope):
            return checked_queue_inventory(
                self.db.engine, self.origin, tenant, before=before, after=after
            )

        for engine in (self.db.engine, self.origin):
            self.addCleanup(cleanup, engine)
            with engine.begin() as db:
                for key in (owner, peer):
                    db.execute(
                        boxes.insert().values(
                            id=key,
                            tenant_id=tenant,
                            domain_id=domain,
                            address=f"{key}@example.test",
                            local_part=str(key),
                            created_by_user_id=creator,
                            password_hash="disabled",
                        )
                    )
                db.execute(
                    links.insert().values(
                        id=account,
                        tenant_id=tenant,
                        mailbox_id=owner,
                        address="external@example.test",
                        imap_host="imap.invalid",
                        smtp_host="smtp.invalid",
                    )
                )

        self.assertEqual(compare(), {})
        self.assertNotIn(str(owner), repr(scope))
        from sqlalchemy import MetaData, Table, text
        from sqlalchemy.schema import DropConstraint

        # Even a privileged test reader can see rows behind a filter. Prove
        # that the evidence check refuses the schema before relying on rows.
        for engine in (self.db.engine, self.origin):
            for table in (boxes, links, m.ScheduledMail.__table__):
                with engine.begin() as db:
                    db.execute(
                        text(
                            f"ALTER TABLE public.{table.name} ENABLE ROW LEVEL SECURITY"
                        )
                    )
                    with self.assertRaisesRegex(ValueError, "queue schema"):
                        scope.verify(db)
                    db.rollback()
            for table in (links, m.ScheduledMail.__table__):
                with engine.begin() as db:
                    (constraint,) = [
                        fk
                        for fk in m.metadata.tables[table.name].foreign_key_constraints
                        if len(fk.elements) == 2
                    ]
                    actual = Table(table.name, MetaData(), autoload_with=db)
                    (link,) = [
                        fk
                        for fk in actual.foreign_key_constraints
                        if list(fk.columns.keys()) == list(constraint.columns.keys())
                    ]
                    db.execute(DropConstraint(link))
                    with self.assertRaisesRegex(ValueError, "queue ownership"):
                        scope.verify(db)
                    db.rollback()
        self.assertEqual(compare(), {})
        for changed in (
            None,
            replace(scope, tenant=uuid4()),
            replace(scope, mailboxes=scope.mailboxes[:1]),
            replace(scope, mailboxes=scope.mailboxes * 2),
            replace(scope, accounts=()),
            replace(scope, accounts=((account, peer),)),
            replace(scope, accounts=scope.accounts * 2),
            replace(scope, jobs=((uuid4(), owner, account),)),
            replace(scope, jobs=((uuid4(), peer, account),)),
            replace(scope, mailboxes=((owner, domain, None),)),
        ):
            with self.assertRaises(ValueError):
                compare(before=changed)
            with self.assertRaises(ValueError):
                compare(after=changed)
        with self.origin.begin() as db:
            db.execute(
                boxes.update()
                .where(boxes.c.id == peer)
                .values(created_by_user_id=uuid4())
            )
        with self.assertRaises(ValueError):
            compare()
        with self.origin.begin() as db:
            db.execute(
                boxes.update()
                .where(boxes.c.id == peer)
                .values(created_by_user_id=creator)
            )
        with self.assertRaises(IntegrityError) as failure:
            with self.origin.begin() as db:
                db.execute(
                    links.update()
                    .where(links.c.id == account)
                    .values(tenant_id=uuid4())
                )
        self.assertEqual(failure.exception.orig.sqlstate, "23503")
        self.assertEqual(compare(), {})
        with self.origin.begin() as db:
            db.execute(
                links.update().where(links.c.id == account).values(mailbox_id=peer)
            )
        with self.assertRaisesRegex(ValueError, "Unexpected scope"):
            compare()
        with self.origin.begin() as db:
            db.execute(
                links.update().where(links.c.id == account).values(mailbox_id=owner)
            )
            db.execute(boxes.delete().where(boxes.c.id == peer))
        with self.assertRaisesRegex(ValueError, "Missing scope"):
            compare()

    def test_migration_matches_models(self):
        from alembic.autogenerate import compare_metadata
        from alembic.migration import MigrationContext

        with self.db.engine.connect() as connection:
            context = MigrationContext.configure(
                connection, opts={"version_table": "imail_schema_version"}
            )
            self.assertEqual(compare_metadata(context, m.metadata), [])

    def test_unversioned_database_cannot_receive_application_writes(self):
        wrong = MailDatabase(
            ServiceConfig(
                HostedConfig("imap", "smtp", "redis://localhost", "test"), SOURCE
            )
        )
        self.addCleanup(wrong.close)
        with self.assertRaisesRegex(RuntimeError, "dedicated"), wrong.engine.connect():
            self.fail("unversioned database opened")

    def test_snapshot_and_no_overwrite(self):
        self.assertEqual(self.counts["mailboxes"], 3)
        self.assertEqual(self.counts["imail_ipay_jobs"], 1)
        self.assertEqual(len(self.counts), 15)
        with self.assertRaisesRegex(RuntimeError, "empty"):
            transfer.copy_snapshot(SOURCE, TARGET)
        with self.assertRaisesRegex(RuntimeError, "populated"):
            self.migrate(TARGET, rollback_empty=True)
        with self.origin.connect() as c:
            self.assertEqual(c.scalar(select(m.documents.c.payload)), "opaque\nvalue")

    def test_isolation_and_office_identity(self):
        with self.db.mailbox(self.tenant, self.owner) as repo:
            self.assertEqual(
                repo.office_owner(identity), "office:hosted:" + str(self.owner)
            )
            self.assertIsNone(repo.scheduled(self.job))
            self.assertEqual(repo.receivable(self.doc)["payload"], "ledger")
        with self.db.mailbox(self.tenant, self.peer) as repo:
            self.assertIsNone(repo.document(self.doc))
        for tenant, owner, account in (
            (self.other, self.owner, None),
            (self.tenant, self.peer, self.account),
            (self.tenant, self.owner, uuid4()),
        ):
            with (
                self.assertRaises(PermissionError),
                self.db.mailbox(tenant, owner, account_id=account),
            ):
                self.fail("scope accepted")
        with self.db.mailbox(self.tenant, self.owner, account_id=self.account) as repo:
            self.assertEqual(
                repo.scheduled(self.job).attachments_json, [{"filename": "a.pdf"}]
            )
            with self.assertRaises(PermissionError):
                repo.document(self.doc)
            repo.add_rule(name="local", conditions={}, actions=[])
        with self.db.mailbox(self.tenant, self.owner) as repo:
            self.assertFalse(repo.rules())

    def test_database_rejects_wrong_owners(self):
        for statement in (
            m.MailboxRule.__table__.insert().values(
                mailbox_id=self.peer, connected_account_id=self.account, name="bad"
            ),
            m.reviews.update().values(reviewer=self.outside),
            m.documents.update().values(mailbox_id=self.peer),
            m.ConnectedMailAccount.__table__.delete(),
            m.MailRelationship.__table__.insert().values(
                mailbox_id=self.owner, tenant_id=self.other, peer_address="a@test"
            ),
        ):
            with (
                self.subTest(statement=str(statement)),
                self.assertRaises(IntegrityError),
                self.db.engine.begin() as c,
            ):
                c.execute(statement)

    def test_accounting_posts_are_scoped(self):
        store, accounts = business.bind(
            encrypt_secret=identity,
            decrypt_secret=identity,
            hash_token=lambda _: "test",
            render=None,
            totals=None,
            reports=None,
        )
        with self.db.sessions() as s:
            self.assertEqual(store.owner(s, "alice@example.test"), self.owner)
            key = accounts.post(
                s,
                self.owner,
                Entry(
                    kind="income",
                    day=store.local_today(),
                    amount="15.00",
                    currency="LSL",
                    description="test",
                    reference="X",
                ),
            )["id"]
        with self.db.mailbox(self.tenant, self.peer) as repo:
            self.assertIsNone(repo.accounting_entry(key))
        with self.assertRaises(IntegrityError), self.db.engine.begin() as c:
            c.execute(
                m.entries.insert().values(
                    id=uuid4(),
                    parent_id=key,
                    mailbox_id=self.peer,
                    payload="opaque",
                    reference_key="other",
                )
            )
