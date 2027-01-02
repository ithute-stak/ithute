from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import Mock, patch

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel
from ithute_imail.compose import hosted, markup, providers, routes


class Attachment(BaseModel):
    filename: str
    content_type: str
    content_b64: str
    invoice_ticket: str


class SubmissionTests(TestCase):
    def setUp(self):
        self.db = Mock()
        self.stage = Mock(return_value=[{"id": "invoice"}])
        self.send = Mock(return_value={"sent": True})
        self.retire = Mock(return_value=True)
        plain, rich = routes.send_models(str, Attachment)
        self.payload = rich(
            to=["User@example.org"],
            bcc=["Hidden@example.org"],
            draft_version={"uidvalidity": 4, "uid": 11},
            attachments=[
                dict(
                    filename="file.pdf",
                    content_type="application/pdf",
                    content_b64="YQ==",
                    invoice_ticket="private",
                )
            ],
        )
        _, self.submit = routes.register_hosted_send(
            APIRouter(),
            cookie="session",
            Session=object,
            get_db=lambda: self.db,
            WebmailSend=plain,
            WebmailRichSend=rich,
            stage_invoices=self.stage,
            http_error=OSError,
            scoped_credentials=lambda *_: ("me@example.org", ""),
            prepare_first_contact=Mock(
                return_value=(Mock(), Mock(public_dict=lambda: {}))
            ),
            decorate_first_contact_text=lambda text, _: text,
            decorate_first_contact_html=lambda text, _: text,
            send_message=Mock(),
            send_rich_message=self.send,
            record_successful_send=Mock(),
            retire_sent_draft=self.retire,
            failure=lambda exc: exc,
        )

    def test_invoice_precondition_prevents_send(self):
        self.stage.side_effect = ValueError()
        with self.assertRaises(HTTPException) as error:
            self.submit(None, self.payload, db=self.db)
        self.assertEqual(error.exception.status_code, 412)
        self.db.rollback.assert_called_once()
        self.send.assert_not_called()
        self.retire.assert_not_called()

    def test_tracking_failure_after_acceptance_does_not_resend(self):
        self.db.commit.side_effect = RuntimeError()
        result = self.submit(None, self.payload, db=self.db)
        self.assertTrue(result["tracking_unconfirmed"])
        self.assertTrue(result["sent"])
        self.send.assert_called_once()
        self.retire.assert_called_once_with("me@example.org", "", 4, 11)
        self.assertNotIn("invoice_ticket", self.send.call_args.args[9][0])

    def test_no_draft_cleanup_without_confirmation(self):
        self.send.return_value = {"sent": False}
        self.assertFalse(self.submit(None, self.payload, db=self.db)["sent"])
        self.db.rollback.assert_called_once()
        self.retire.assert_not_called()


class DeliveryTests(TestCase):
    @patch("smtplib.SMTP")
    def test_hidden_envelope_and_threading_survive_sent_copy_failure(self, smtp):
        sender = hosted.RichSender(
            timeout=lambda: 10,
            sender_header=str,
            tls_context=Mock(),
            imap=Mock(side_effect=OSError()),
            ensure_folder=Mock(),
            append_sent=Mock(),
            smtp_endpoint=lambda: ("example.org", 587),
            signature=lambda _: "",
            learn_contacts_from_headers=Mock(),
        )
        result = sender.send_rich_message(
            "me@example.org",
            "",
            ["a@example.org"],
            [],
            ["b@example.org"],
            "Subject",
            "body",
            "<b>body</b>",
            in_reply_to="<original>",
            references="<before> <original>",
        )
        self.assertTrue(result["sent"])
        send = smtp.return_value.__enter__.return_value.send_message
        send.assert_called_once()
        msg = send.call_args.args[0]
        self.assertIsNone(msg.get("Bcc"))
        self.assertEqual(
            send.call_args.kwargs["to_addrs"], ["a@example.org", "b@example.org"]
        )
        self.assertEqual(msg["In-Reply-To"], "<original>")
        self.assertEqual(msg["References"], "<before> <original>")

    def test_connected_delivery_rejects_bad_images_before_smtp(self):
        smtp = Mock()
        sender = providers.ProviderSender(
            error=ValueError,
            label="connected-account",
            sender=lambda c: c.address,
            attachment_rows=Mock(),
            smtp=smtp,
            imap=Mock(),
            list_folder_names=Mock(),
            folder_for=Mock(),
            ensure_folder=Mock(),
        )
        with self.assertRaisesRegex(ValueError, "Invalid inline picture"):
            sender.send(
                SimpleNamespace(address="me@example.org"),
                to=["a@example.org"],
                cc=[],
                bcc=[],
                subject="",
                body_text="",
                body_html='<img src="data:image/png;base64,YQ==">',
            )
        smtp.assert_not_called()

    def test_script_removal_and_invalid_attachment_rejection(self):
        self.assertNotIn(
            "<script", markup.sanitize_html("<b>hello</b><script>bad()</script>")
        )
        with self.assertRaises(markup.WebmailError):
            markup._attachment_payloads([{"content_b64": "??"}])
