from datetime import datetime, timedelta, timezone
from uuid import uuid4
import unittest

from ithute_billing.trial_policy import (
    LIMIT_KEYS, USAGE_KEYS, TrialOffers, receipt, review, subscription_id, verify_receipt,
)


class TrialPolicyTests(unittest.TestCase):
    def setUp(self):
        self.tenant, self.plan = uuid4(), uuid4()
        self.now = datetime(2027, 1, 1, tzinfo=timezone.utc)
        self.usage = dict.fromkeys(USAGE_KEYS, 0)
        self.limits = dict.fromkeys(LIMIT_KEYS, 3)
        self.checked = review(self.tenant, "actor", "start", self.plan, "Evaluation",
                              "free-eval", 14, "a"*64, self.usage, self.limits)
        self.ident = subscription_id(self.checked)
        self.start = receipt(self.checked, self.ident, self.now,
                             self.now+timedelta(days=14), self.now)

    def test_explicit_policy_copy_and_scope(self):
        source = {self.tenant: {self.plan: 14}}
        offers = TrialOffers(source)
        source[self.tenant][self.plan] = 30
        self.assertEqual(offers.for_tenant(self.tenant)[self.plan], 14)
        self.assertFalse(offers.for_tenant(uuid4()))
        self.assertFalse(TrialOffers({}).for_tenant(self.tenant))
        with self.assertRaises(TypeError):
            offers.for_tenant(self.tenant)[self.plan] = 2
        for value in (True, 0, -1, 91, 1.2):
            with self.subTest(value=value), self.assertRaises(ValueError):
                TrialOffers({self.tenant: {self.plan: value}})

    def test_distinct_actor_tenant_source_and_limits_change_review(self):
        for changed in (
            review(uuid4(), "actor", "start", self.plan, "Evaluation", "free-eval", 14, "a"*64, self.usage, self.limits),
            review(self.tenant, "other", "start", self.plan, "Evaluation", "free-eval", 14, "a"*64, self.usage, self.limits),
            review(self.tenant, "actor", "start", self.plan, "Evaluation", "free-eval", 14, "b"*64, self.usage, self.limits),
            review(self.tenant, "actor", "start", self.plan, "Evaluation", "free-eval", 14, "a"*64, self.usage, dict(self.limits, mailboxes=4)),
            review(self.tenant, "actor", "start", self.plan, "Evaluation", "free-eval", 14, "a"*64, dict(self.usage, mailboxes=1), self.limits),
        ):
            self.assertNotEqual(changed["review"], self.checked["review"])
            self.assertNotEqual(subscription_id(changed), self.ident)

    def test_replay_preserves_exact_id_and_explicit_period(self):
        self.assertEqual(verify_receipt(self.start), self.start)
        self.assertEqual(subscription_id(self.checked), self.ident)
        for key, value in (("days", 15), ("tenant_id", str(uuid4())),
                           ("subscription_id", str(uuid4())), ("end", self.start["start"]),
                           ("recorded", self.start["end"]), ("limits", {}),
                           ("actor", "other"), ("receipt_digest", "f"*64)):
            with self.subTest(key=key), self.assertRaises(ValueError):
                verify_receipt(dict(self.start, **{key: value}))

    def test_cancellation_links_original_period_and_is_different_request(self):
        check = review(self.tenant, "other-manager", "cancel", self.plan, "Evaluation",
                       "free-eval", 14, "a"*64, None, self.limits,
                       prior=self.start["receipt_digest"])
        saved = receipt(check, self.ident, self.now, self.now+timedelta(days=14),
                        self.now+timedelta(days=1))
        self.assertEqual(saved["prior"], self.start["receipt_digest"])
        self.assertEqual(saved["subscription_id"], self.start["subscription_id"])
        self.assertEqual(saved["start"], self.start["start"])
        self.assertNotEqual(saved["review"], self.start["review"])
        with self.assertRaises(ValueError):
            receipt(check, self.ident, self.now, self.now+timedelta(days=14),
                    self.now-timedelta(seconds=1))
