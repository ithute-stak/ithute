import unittest
from uuid import uuid4
from datetime import datetime, timedelta, timezone
from sqlalchemy import create_engine, select, func
from sqlalchemy.orm import Session
from ithute_billing.models import (
    Base,
    BillingPlan,
    SubscriptionStatus,
    UsageSnapshot,
    BillingInvoice,
    InvoiceStatus,
)
from ithute_billing.service import Billing
from ithute_billing.database import invoices, payments
from ithute_billing.usage import Usage


class Workflows(unittest.TestCase):
    def setUp(self):
        engine = create_engine(
            "sqlite://", execution_options={"schema_translate_map": {"billing": None}}
        )
        self.addCleanup(engine.dispose)
        Base.metadata.create_all(engine)
        self.db = Session(engine)
        self.addCleanup(self.db.close)
        self.tenant = uuid4()
        self.reads = 0

        def usage(db, tid):
            self.assertEqual(tid, self.tenant)
            self.reads += 1
            return Usage(tid, 12, 1, 0, 0, 0, 0, 0, 0, 0).metrics()

        self.service = Billing(usage)
        self.service.ensure_default_plans(self.db)
        self.plan = self.db.scalar(
            select(BillingPlan).where(BillingPlan.code == "starter")
        )
        self.plan.allow_metered_overages = True
        self.plan.overage_mailbox_minor = 50
        self.db.commit()
        self.sub = self.service.assign_subscription(
            self.db, self.tenant, self.plan, SubscriptionStatus.active
        )

    def invoice(self):
        return self.service.generate_invoice(self.db, self.tenant)

    def test_invoice_snapshot(self):
        bill = self.invoice()
        self.assertEqual(bill.id, self.invoice().id)
        self.assertEqual(self.reads, 1)
        self.assertEqual(
            self.db.get(UsageSnapshot, bill.usage_snapshot_id).mailboxes, 12
        )
        self.assertEqual(bill.total_minor, self.plan.monthly_price_minor + 100)
        self.assertEqual(len(invoices(self.db, self.tenant)), 1)
        self.assertFalse(invoices(self.db, uuid4()))

    def test_failure_rolls_back_snapshot(self):
        from sqlalchemy import event

        def fail(*args):
            raise RuntimeError("aborted")

        event.listen(BillingInvoice, "before_insert", fail)
        self.addCleanup(event.remove, BillingInvoice, "before_insert", fail)
        with self.assertRaises(RuntimeError):
            self.invoice()
        self.db.rollback()
        self.assertEqual(
            self.db.scalar(select(func.count()).select_from(UsageSnapshot)), 0
        )

    def test_access_and_grace(self):
        def allowed():
            return self.service.entitlement_decision(self.db, self.tenant, "mailbox")[
                "allowed"
            ]

        self.assertTrue(allowed())
        self.sub.status = SubscriptionStatus.canceled
        self.assertFalse(allowed())
        self.sub.status = SubscriptionStatus.past_due
        self.sub.grace_ends_at = datetime.now(timezone.utc)
        self.assertFalse(allowed())
        self.plan.allow_metered_overages = False
        self.sub.status = SubscriptionStatus.active
        self.assertFalse(allowed())

    def test_trial_boundaries_apply_to_included_and_metered_resources(self):
        start = datetime(2026, 12, 1, tzinfo=timezone.utc)
        end = start + timedelta(days=7)
        tick = timedelta(microseconds=1)
        self.sub.status = SubscriptionStatus.trialing
        self.sub.current_period_start = start
        self.sub.current_period_end = end
        self.sub.grace_ends_at = end + timedelta(days=90)
        self.db.commit()
        # Reload SQLite's timezone-naive representation of the stored UTC values.
        self.db.expire_all()
        for resource in ("storage", "mailbox"):
            for when, allowed in (
                (start - tick, False), (start, True), (end - tick, True),
                (end, False), (end + timedelta(days=30), False),
            ):
                with self.subTest(resource=resource, when=when):
                    decision = self.service.entitlement_decision(
                        self.db, self.tenant, resource, now=when,
                    )
                    self.assertIs(decision["allowed"], allowed)
                    if allowed:
                        self.assertIs(decision["metered_overage"], resource == "mailbox")
        self.assertEqual(self.sub.status, SubscriptionStatus.trialing)
        self.assertFalse(self.db.dirty)
        self.assertFalse(invoices(self.db, self.tenant))
        self.assertFalse(payments(self.db, self.tenant))

    def test_invalid_trial_does_not_change_active_or_past_due_policy(self):
        now = datetime(2026, 12, 1, tzinfo=timezone.utc)
        self.sub.current_period_start = now
        self.sub.current_period_end = now

        def allowed():
            return self.service.entitlement_decision(
                self.db, self.tenant, "storage", now=now
            )["allowed"]

        self.sub.status = SubscriptionStatus.trialing
        self.assertFalse(allowed())
        self.sub.current_period_end = now - timedelta(days=1)
        self.assertFalse(allowed())
        self.sub.status = SubscriptionStatus.active
        self.assertTrue(allowed())
        self.sub.status = SubscriptionStatus.past_due
        self.sub.grace_ends_at = now + timedelta(days=1)
        self.db.commit()
        self.assertTrue(allowed())
        self.sub.grace_ends_at = now
        self.db.commit()
        self.assertFalse(allowed())

    def test_record_only_payment(self):
        bill = self.invoice()

        def receive(tid, raw=b"synthetic", valid=True):
            return self.service.process_payment_event(
                self.db,
                "fake",
                "evt",
                "invoice.paid",
                {"tenant_id": str(tid), "invoice_id": str(bill.id)},
                raw,
                valid,
            )

        with self.assertRaises(ValueError):
            receive(uuid4())
        with self.assertRaises(ValueError):
            receive(self.tenant, valid=False)
        self.assertEqual(bill.status, InvoiceStatus.open)
        self.assertFalse(receive(self.tenant)[1])
        self.assertTrue(receive(self.tenant)[1])
        with self.assertRaises(ValueError):
            receive(self.tenant, b"changed")
        with self.assertRaises(ValueError):
            receive(uuid4())
        self.assertEqual(bill.status, InvoiceStatus.paid)
        self.assertFalse(payments(self.db, uuid4()))
        self.assertEqual(len(payments(self.db, self.tenant)), 1)
        self.assertNotIn("payload_hash", payments(self.db, self.tenant)[0])
