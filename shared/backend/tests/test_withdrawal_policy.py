from unittest import TestCase

from ithute_shared.login.withdrawal_policy import (
    WithdrawalPolicy, make_review, make_receipt, validate_receipt,
)


class WithdrawalPolicyTests(TestCase):
    def setUp(self):
        self.args = dict(account="fixture-account", tenant="one", subject="actor",
                         issuer="https://fixture.invalid", external="synthetic-external",
                         sessions=["c" * 64, "a" * 64])

    def test_trusted_config_is_exact_and_immutable(self):
        pairs = [["one", "actor"]]
        policy = WithdrawalPolicy(pairs)
        pairs[0][1] = "other"
        self.assertTrue(policy.permits("one", "actor"))
        self.assertFalse(policy.permits("one", "other"))
        self.assertFalse(policy.permits("two", "actor"))
        for bad in ("one", [("one", "actor"), ("one", "actor")], [("one", "")],
                    [("one ", "actor")], [("one", "actor", "extra")]):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                WithdrawalPolicy(bad)

    def test_review_binds_exact_binding_and_set_order_independent(self):
        checked = make_review(**self.args)
        self.assertEqual(checked, make_review(**dict(self.args, sessions=list(reversed(self.args["sessions"])))))
        self.assertEqual(checked["sessions"], 2)
        for key, value in (("account", "other-account"), ("tenant", "two"), ("subject", "other"),
                           ("issuer", "https://other.invalid"), ("external", "different"),
                           ("sessions", ["d" * 64, "a" * 64])):
            self.assertNotEqual(checked["review"], make_review(**dict(self.args, **{key: value}))["review"])
        self.assertEqual(set(checked), {"version", "product", "tenant", "subject", "review", "sessions"})
        for secret in ("synthetic-external", "fixture-account", "https://fixture.invalid", "a" * 64):
            self.assertNotIn(secret, str(checked))
        for invalid in (["a" * 64, "a" * 64], ["x"], [None, "a" * 64], ["bad"] * 257, [format(i, "064x") for i in range(257)]):
            with self.assertRaises(ValueError):
                make_review(**dict(self.args, sessions=invalid))

    def test_receipt_is_versioned_and_exact(self):
        reviewed = make_review(**self.args)
        saved = make_receipt(reviewed, 123)
        self.assertEqual(validate_receipt(saved, "one", "actor"), saved)
        self.assertEqual({key: saved[key] for key in reviewed}, reviewed)
        for key, value in (("sessions", 3), ("withdrawn", False), ("recorded_at", 0), ("recorded_at", 253402300800),
                           ("review", "b" * 64), ("tenant", "two"), ("subject", "other")):
            with self.assertRaises(ValueError):
                validate_receipt(dict(saved, **{key: value}), "one", "actor")
        for tenant, subject in (("two", "actor"), ("one", "other")):
            with self.assertRaises(ValueError):
                validate_receipt(saved, tenant, subject)
