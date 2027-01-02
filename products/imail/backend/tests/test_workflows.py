"""Exercise the public workflow boundary without the Ithute host."""

import unittest
from types import SimpleNamespace
from unittest.mock import MagicMock, patch
from uuid import uuid4

from fastapi import HTTPException
from ithute_imail import workflows
from ithute_imail.errors import WebmailError


class MailWorkflows(unittest.TestCase):
    def setUp(self):
        self.db = MagicMock()
        self.db.__enter__.return_value = self.db
        self.provider = MagicMock()
        self.worker = workflows.bind_productivity_scheduler(
            ConnectedMailAccount=object,
            ConnectedMailError=RuntimeError,
            Mailbox=object,
            MailboxStatus=SimpleNamespace(active="active"),
            ScheduledMail=object,
            SessionLocal=lambda: self.db,
            config_for_account=self.provider.config,
            decrypt_secret=self.provider.decrypt,
            retire_sent_draft=self.provider.retire,
            send_connected=self.provider.send_connected,
            send_rich_message=self.provider.send_hosted,
            stage_invoices=self.provider.stage,
            start_worker=self.provider.start_reminders,
        )

    def test_worker_has_one_owner(self):
        with patch("ithute_imail.productivity.scheduler.threading.Thread") as thread:
            for _ in range(10):
                self.worker.start_scheduled_mail_worker()
            thread.return_value.start.assert_called_once()
            self.provider.start_reminders.assert_called_once()

    def test_scheduler_restarts_after_idempotent_shutdown(self):
        with patch("ithute_imail.productivity.scheduler.threading.Thread") as thread:
            first = self.worker.start_scheduled_mail_worker()
            first()
            second = self.worker.start_scheduled_mail_worker()
            first()
            self.assertIsNone(self.worker.start_scheduled_mail_worker())
            second()
            self.assertEqual(thread.return_value.join.call_count, 2)
            self.assertEqual(self.provider.start_reminders.return_value.call_count, 2)

    def test_replayed_sent_job_does_not_dispatch(self):
        self.db.get.return_value = SimpleNamespace(status="sent")
        self.worker._deliver(str(uuid4()))
        self.assertEqual(self.provider.mock_calls, [])
        self.db.commit.assert_not_called()

    def test_disconnected_job_never_falls_back_to_hosted(self):
        owner = SimpleNamespace(id=uuid4(), status="active")
        row = SimpleNamespace(
            status="sending",
            mailbox_id=owner.id,
            connected_account_id=uuid4(),
            attachments_json=[],
            auth_secret_encrypted="unused",
        )
        self.db.get.side_effect = [row, owner, SimpleNamespace(mailbox_id=uuid4())]
        self.worker._deliver(str(uuid4()))
        self.assertEqual(row.status, "failed")
        self.assertIsNone(row.auth_secret_encrypted)
        self.assertEqual(self.provider.mock_calls, [])

    def test_migration_rejects_expired_session_and_foreign_source(self):
        routes = workflows.bind_migration_connected(
            ConnectedMailAccount=object,
            ConnectedMailError=ValueError,
            MailMigrationJob=object,
            Mailbox=object,
            MailboxStatus=object,
            SessionLocal=lambda: self.db,
            WebmailError=WebmailError,
            config_for_account=self.provider.config,
            get_db=lambda: self.db,
            migrate_imap_mailbox=self.provider.migrate,
            session_credentials=MagicMock(side_effect=WebmailError("expired")),
            settings=SimpleNamespace(webmail_session_cookie_name="mail"),
        )
        with self.assertRaises(HTTPException) as stale:
            routes._owner("stale", self.db)
        self.assertEqual(stale.exception.status_code, 401)
        self.db.scalar.assert_not_called()
        self.db.get.return_value = SimpleNamespace(mailbox_id=uuid4())
        with self.assertRaises(HTTPException) as foreign:
            routes._account(self.db, SimpleNamespace(id=uuid4()), uuid4())
        self.assertEqual(foreign.exception.status_code, 404)
        self.assertEqual(self.provider.mock_calls, [])
