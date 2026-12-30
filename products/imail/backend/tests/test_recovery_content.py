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
