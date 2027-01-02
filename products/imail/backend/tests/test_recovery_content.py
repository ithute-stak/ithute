import unittest
from base64 import b64encode

from ithute_imail.workers.content import require_content


class RecoveryContent(unittest.TestCase):
    def setUp(self):
        self.part = dict(
            filename="résumé.pdf", content_type="application/pdf", content_b64="AQ=="
        )
        self.fields = dict(
            to_json=["recipient@example.invalid"],
            cc_json=[],
            bcc_json=[],
            subject="Example",
            body_text="",
            body_html="",
            attachments_json=[self.part],
        )

    def test_valid_quantum_boundaries_and_empty_list(self):
        require_content(self.fields | dict(attachments_json=[]))
        for size in (1, 2, 3, 49151, 49152, 49153):
            data = b64encode(b"x" * size).decode("ascii")
            require_content(
                self.fields
                | dict(attachments_json=[self.part | dict(content_b64=data)])
            )

    def test_attachment_damage_and_unsupported_links(self):
        for data in (
            "",
            "AQ==AQ==",
            "AB==",
            "AQ",
            "AQ==\n",
            "é" * 4,
            "A" * 65534 + "==" + "AQ==",
            0,
            None,
        ):
            with self.assertRaisesRegex(ValueError, "attachment"):
                require_content(
                    self.fields
                    | dict(attachments_json=[self.part | dict(content_b64=data)])
                )
        for part in (
            self.part | dict(invoice_ticket="private"),
            self.part | dict(filename="file\nname"),
            self.part | dict(content_type=""),
            {"filename": "private"},
            None,
        ):
            with self.assertRaises(ValueError) as problem:
                require_content(self.fields | dict(attachments_json=[part]))
            self.assertNotIn("private", str(problem.exception))

    def test_scheduler_limits_and_types(self):
        for changes in (
            dict(to_json=[]),
            dict(bcc_json="private"),
            dict(cc_json=[False]),
            dict(cc_json=["recipient@example.invalid"] * 101),
            dict(subject="Example\r\n"),
            dict(body_html="a" * 2_000_001),
            dict(attachments_json=[self.part] * 21),
            dict(attachments_json={}),
            dict(attachments_json=[self.part | dict(content_b64="A" * 1_100_004)] * 20),
        ):
            with self.assertRaises(ValueError):
                require_content(self.fields | changes)

    def test_evidence_binds_content_order_schedule_and_scope(self):
        from dataclasses import replace
        from datetime import datetime, timedelta, timezone
        from uuid import uuid4
        from ithute_imail.workers.content import measure_content

        tenant = uuid4()
        now = datetime.now(timezone.utc)
        extra = self.part | dict(
            content_b64=b64encode(bytes(range(256)) * 193).decode()
        )
        fields = self.fields | dict(
            id=uuid4(),
            mailbox_id=uuid4(),
            connected_account_id=None,
            request_read_receipt=False,
            scheduled_at=now,
            attachments_json=[self.part, extra],
        )
        expected = measure_content(tenant, fields)
        expected.validate()
        self.assertEqual(expected.lengths, (1, 49408))
        self.assertNotIn(expected.digest, repr(expected))
        self.assertNotIn(str(fields["id"]), repr(expected))
        other_zone = now.astimezone(timezone(timedelta(hours=2)))
        self.assertEqual(
            expected, measure_content(tenant, fields | dict(scheduled_at=other_zone))
        )
        self.assertNotEqual(expected, measure_content(uuid4(), fields))
        for change in (
            dict(id=uuid4()),
            dict(mailbox_id=uuid4()),
            dict(connected_account_id=uuid4()),
            dict(scheduled_at=now + timedelta(microseconds=1)),
            dict(request_read_receipt=True),
            dict(subject="Other"),
            dict(body_text="Other"),
            dict(body_html="<b>Other</b>"),
            dict(to_json=["other@example.invalid"]),
            dict(cc_json=["other@example.invalid"]),
            dict(bcc_json=["other@example.invalid"]),
            dict(attachments_json=[extra, self.part]),
            dict(attachments_json=[self.part | dict(content_b64="Ag=="), extra]),
            dict(attachments_json=[self.part | dict(filename="changed"), extra]),
            dict(attachments_json=[self.part | dict(content_type="text/plain"), extra]),
        ):
            self.assertNotEqual(expected, measure_content(tenant, fields | change))
        for bad in (
            dict(lengths=(True,)),
            dict(lengths=[1]),
            dict(lengths=(0,)),
            dict(digest="x" * 64),
            dict(job=None),
        ):
            with self.assertRaises(ValueError):
                replace(expected, **bad).validate()
        for bad in (
            dict(request_read_receipt=0),
            dict(scheduled_at=now.replace(tzinfo=None)),
        ):
            with self.assertRaises(ValueError):
                measure_content(tenant, fields | bad)

    def test_evidence_v1_interoperability(self):
        from datetime import datetime, timezone
        from uuid import UUID
        from ithute_imail.workers.content import measure_content

        # Fixed vector from an independently serialized v1 record. Attachment
        # bytes are 41 00 ff. The evidence must not hash the Base64 spelling.
        proof = measure_content(
            UUID(int=1),
            dict(
                id=UUID(int=2),
                mailbox_id=UUID(int=3),
                connected_account_id=None,
                scheduled_at=datetime(2026, 12, 30, 1, 2, 3, 4, tzinfo=timezone.utc),
                to_json=["a@example.invalid"],
                cc_json=[],
                bcc_json=[],
                subject="Receipt",
                body_text="Body",
                body_html="",
                request_read_receipt=False,
                attachments_json=[
                    dict(
                        filename="data.bin",
                        content_type="application/octet-stream",
                        content_b64="QQD/",
                    )
                ],
            ),
        )
        self.assertEqual(proof.lengths, (3,))
        self.assertEqual(
            proof.digest,
            "a85d20ac3a21c2aa8dd864336bef08181e4e0be5ee5b8d04f31c7ffd71c36cad",
        )


class ApprovalBatchShape(unittest.TestCase):
    """No database is needed to reject malformed immutable review batches."""

    def test_batch_scope_bounds_and_deterministic_order(self):
        from dataclasses import replace
        from datetime import UTC, datetime
        from uuid import UUID
        from ithute_imail.workers.content import ContentV1
        from ithute_imail.workers.recovery import (
            AcceptanceV1, DeliveryReviewV1, SenderV1, _approval_batch,
        )

        stamp = datetime(2027, 1, 1, tzinfo=UTC)
        tenant, other = UUID(int=1), UUID(int=2)
        sender = SenderV1(UUID(int=3), UUID(int=4), "fixture@example.invalid",
                          stamp, stamp, stamp, None)

        def approved(box, job):
            return DeliveryReviewV1(
                AcceptanceV1(tenant, UUID(int=box), None, UUID(int=job), stamp),
                sender, ContentV1(UUID(int=job), "0" * 64, (1,)),
            )

        first, second, third = approved(10, 20), approved(10, 21), approved(11, 19)
        self.assertEqual(_approval_batch(tenant, (third, second, first)), (first, second, third))
        foreign = replace(second, receipt=replace(second.receipt, tenant=other))
        bad_job = replace(first, content=replace(first.content, job=second.receipt.job))
        for reviews in ((), [first], (first, first), (first, foreign), (bad_job,),
                        tuple(approved(10, n) for n in range(100, 229))):
            with self.subTest(size=len(reviews)), self.assertRaises(ValueError):
                _approval_batch(tenant, reviews)
        with self.assertRaises(ValueError):
            _approval_batch(UUID(int=0), (first,))
        with self.assertRaises(ValueError):
            _approval_batch(tenant, (replace(first, receipt=replace(first.receipt, sent_at=stamp.replace(tzinfo=None))),))
