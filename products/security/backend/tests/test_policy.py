from datetime import datetime, timedelta, timezone
import hmac
from types import SimpleNamespace
from unittest import TestCase
from uuid import uuid4

from ithute_security.approvals import (
    SecurityApprovalError,
    approval_log,
    consume,
    decision,
    request_values,
)
from ithute_security.audit import audit_metadata, sign_entry, verify_entry
from ithute_security.monitoring import audit_health, audit_security_severity
from ithute_security.overview import Signal, Snapshot, overview
from ithute_security.permissions import (
    COMMERCIAL_SERVICE_MUTATIONS,
    RESELLER_DELEGATED_PERMISSIONS,
    finance_required_role,
    permits_finance,
)


class SecurityPolicy(TestCase):
    def setUp(self):
        self.now = datetime.now(timezone.utc)
        self.owner = uuid4()
        self.reviewer = uuid4()
        self.target = dict(
            action="mail_node.failover", resource_type="node", resource_id="one"
        )
        payload = SimpleNamespace(**self.target, payload={"snapshot": "A"})
        self.row = SimpleNamespace(
            **request_values(payload, self.owner, self.now, 10),
            id=uuid4(),
            status="pending",
            consumed_at=None,
        )

    def test_approval_is_specific_and_single_use(self):
        with self.assertRaises(SecurityApprovalError):
            decision(self.row, self.owner, self.now, approve=True)
        decision(self.row, self.reviewer, self.now, approve=True)
        self.assertEqual(self.row.approved_by_user_id, self.reviewer)
        self.assertNotIn(
            "snapshot",
            approval_log(self.row, self.reviewer, "approve")["metadata_json"],
        )
        for key in self.target:
            with self.assertRaises(SecurityApprovalError):
                consume(self.row, self.now, **{**self.target, key: "other"})
        with self.assertRaises(SecurityApprovalError):
            consume(self.row, self.now, **self.target, payload_match={"snapshot": "B"})
        consume(self.row, self.now, **self.target, payload_match={"snapshot": "A"})
        with self.assertRaises(SecurityApprovalError):
            consume(self.row, self.now, **self.target)

    def test_expired_and_rejected(self):
        with self.assertRaises(SecurityApprovalError):
            decision(self.row, self.reviewer, self.row.expires_at, approve=True)
        self.assertEqual(self.row.status, "expired")
        self.row.status = "pending"
        decision(self.row, self.reviewer, self.now, approve=False)
        self.assertEqual(self.row.status, "rejected")
        with self.assertRaises(SecurityApprovalError):
            decision(self.row, self.reviewer, self.now, approve=True)

    def test_permissions(self):
        self.assertNotIn("billing.manage", RESELLER_DELEGATED_PERMISSIONS)
        self.assertNotIn("billing.read", COMMERCIAL_SERVICE_MUTATIONS)
        self.assertEqual(
            finance_required_role("POST", "/api/v1/finance/general-ledger/accounts"),
            "admin",
        )
        self.assertTrue(permits_finance("approver", "clerk"))
        self.assertFalse(permits_finance("clerk", "approver"))
        self.assertFalse(permits_finance("owner", "viewer"))

    def test_audit_format_and_chain(self):
        def sign(data):
            return hmac.digest(b"synthetic-test-key", data, "sha256").hex()

        def verify(row):
            return verify_entry(row, sign)

        rows = []
        anchor = "genesis"
        for n in range(2):
            row = SimpleNamespace(
                tenant_id="a",
                actor_user_id="operator",
                action="security.approval.request",
                resource_type="node",
                resource_id=str(n),
                metadata_json='{"outcome":"ok","_audit_integrity_signature":"discard"}',
            )
            sign_entry(row, anchor, sign)
            anchor = verify(row)["signature"]
            rows.append(row)
        self.assertTrue(audit_health(rows, verify)["healthy"])
        self.assertFalse(audit_health(rows[::-1], verify)["healthy"])
        rows[0].resource_id = "other"
        self.assertEqual(audit_health(rows, verify)["invalid_signatures"], 1)
        self.assertEqual(
            audit_metadata(None, "a" * 900, None, "failure", -1)["retry_after"], 0
        )

    def test_monitoring_and_scope(self):
        current = Signal("a", "medium", self.now)
        old = Signal("a", "critical", self.now - timedelta(days=2))
        report = overview(Snapshot("a", True, (old, current)), "a", self.now)
        self.assertEqual((report["events_total"], report["posture"]), (1, "attention"))
        self.assertEqual(
            overview(Snapshot("a", False, ()), "a", self.now)["posture"], "critical"
        )
        self.assertEqual(
            audit_security_severity("mail_node.failover.complete"), "critical"
        )
        for snapshot in (Snapshot("b", True, ()), Snapshot("b", True, (current,))):
            with self.assertRaises(ValueError):
                overview(snapshot, "a" if not snapshot.signals else "b", self.now)
