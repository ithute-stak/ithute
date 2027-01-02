"""Offline recovery checks for a simulated mailbox store separate from PostgreSQL."""

from email.message import EmailMessage
from unittest import TestCase
from unittest.mock import Mock

from ithute_imail.inbox.hosted import HostedMailbox, WebmailError, _select, _fetch_raw
from ithute_imail.inbox.providers import _message_json
from ithute_imail.notifications.events import mailbox_counts


class SnapshotMailbox:
    """Read-only IMAP double. Reusing a UID under another owner is intentional."""

    def __init__(self, records):
        self.records = records
        self.folder = None
        self.closed = False
        self.offline = False

    def list(self):
        return "OK", [
            b'(\\Noselect) "/" "Parent"',
            b'() "/" "Old messages"',
            b'() "/" "INBOX"',
        ]

    def status(self, name, fields):
        if self.offline:
            raise TimeoutError("simulated outage")
        if fields != "(MESSAGES UNSEEN)" or name not in ('"INBOX"', '"Old messages"'):
            raise AssertionError("Unexpected folder lookup")
        items = self.records[name.strip('"')]
        unseen = sum(not seen for _, seen in items.values())
        return "OK", [f"{name} (UNSEEN {unseen} MESSAGES {len(items)})".encode()]

    def select(self, name, readonly):
        if not readonly:
            raise AssertionError("Recovery cannot open writable folders")
        self.folder = self.records[name]
        return "OK", []

    def uid(self, action, *args):
        if self.offline:
            raise TimeoutError("simulated outage")
        if action == "search":
            return "OK", [" ".join(self.folder).encode()]
        if action != "fetch" or args[1] != "(BODY.PEEK[] FLAGS)":
            raise AssertionError("Unexpected recovery operation")
        if args[0] not in self.folder:
            return "NO", []
        content, seen = self.folder[args[0]]
        return "OK", [(b"FLAGS (\\Seen)" if seen else b"FLAGS ()", content)]

    def logout(self):
        self.closed = True


def message(subject, attachment):
    mail = EmailMessage()
    mail["Subject"] = subject
    mail["Message-ID"] = "<fixture@example.invalid>"
    mail.set_content("Recovered text · " + subject)
    mail.add_attachment(
        attachment,
        maintype="application",
        subtype="octet-stream",
        filename="fixture.bin",
    )
    return mail.as_bytes()


class MailboxRecovery(TestCase):
    def setUp(self):
        self.address = "sample@example.invalid"
        self.other = "other@example.invalid"
        self.records = {
            self.address: {
                "INBOX": {
                    "1": (message("Old", b"older"), True),
                    "2": (message("Résumé", bytes(range(256))), False),
                },
                "Old messages": {"1": (message("Archive", b"archived"), True)},
            },
            self.other: {
                "INBOX": {"2": (message("Other", b"private"), True)},
                "Old messages": {},
            },
        }
        self.clients = []
        self.offline = False

        def connect(address, password):
            if address not in self.records or password != "synthetic":
                raise PermissionError("No fixture")
            client = SnapshotMailbox(self.records[address])
            client.offline = self.offline
            self.clients.append(client)
            return client

        self.connect = connect
        self.unused = Mock(side_effect=AssertionError("Unexpected side effect"))
        self.api = HostedMailbox(
            connect,
            lambda client: client.logout(),
            _select,
            _fetch_raw,
            self.unused,
            _message_json,
            self.unused,
            self.unused,
            self.unused,
            self.unused,
        )

    def tearDown(self):
        self.assertTrue(all(c.closed for c in self.clients))
        self.unused.assert_not_called()

    def verify(self):
        expected = [
            dict(name="INBOX", messages=2, unseen=1),
            dict(name="Old messages", messages=1, unseen=0),
        ]
        self.assertEqual(
            mailbox_counts(self.connect, self.address, "synthetic"), expected
        )
        page = self.api.messages_with_bodies(self.address, "synthetic", limit=2)
        self.assertEqual(page["total"], 2)
        self.assertEqual(page["skipped"], 0)
        first, second = page["items"]
        self.assertEqual(first["uid"], "2")
        self.assertFalse(first["seen"])
        self.assertTrue(second["seen"])
        self.assertEqual(first["body_text"].strip(), "Recovered text · Résumé")
        self.assertEqual(first["attachments"][0]["size"], 256)
        self.assertEqual(
            self.api.attachment(self.address, "synthetic", "2", "INBOX", 0),
            ("fixture.bin", "application/octet-stream", bytes(range(256))),
        )
        self.assertEqual(
            self.api.attachment(self.other, "synthetic", "2", "INBOX", 0)[2], b"private"
        )
        self.assertEqual(
            self.api.attachment(self.address, "synthetic", "1", "Old messages", 0)[2],
            b"archived",
        )
        with self.assertRaises(WebmailError):
            self.api.attachment(self.address, "synthetic", "2", "INBOX", 1)
        self.assertEqual(
            mailbox_counts(self.connect, self.address, "synthetic"), expected
        )

    def test_read_only_reopen_with_independent_content_snapshot(self):
        # Use an in-memory provider backup. No IMAP commands leave this process.
        from base64 import b64encode, b64decode
        import json
        from ithute_imail.standalone.runtime import MailboxArchive
        from secrets import token_bytes
        from base64 import urlsafe_b64encode

        key = urlsafe_b64encode(token_bytes(32))
        self.verify()
        backup = MailboxArchive(key).seal(
            "synthetic-inboxes",
            json.dumps(
                [
                    (owner, folder, uid, b64encode(raw).decode("ascii"), seen)
                    for owner, folders in self.records.items()
                    for folder, items in folders.items()
                    for uid, (raw, seen) in items.items()
                ]
            ).encode(),
        )
        with self.assertRaises(ValueError):
            MailboxArchive(urlsafe_b64encode(token_bytes(32))).open(
                "synthetic-inboxes", backup
            )
        with self.assertRaises(ValueError):
            MailboxArchive(key).open("other-inboxes", backup)
        with self.assertRaises(ValueError):
            MailboxArchive(key).open("synthetic-inboxes", backup[:-10])
        recovered = {
            owner: {folder: {} for folder in folders}
            for owner, folders in self.records.items()
        }
        for owner, folder, uid, payload, seen in json.loads(
            MailboxArchive(key).open("synthetic-inboxes", backup)
        ):
            self.assertNotIn(uid, recovered[owner][folder])
            recovered[owner][folder][uid] = (b64decode(payload, validate=True), seen)
        self.assertEqual(recovered, self.records)
        self.records = recovered
        self.verify()

    def test_offline_probe_does_not_change_unread_counts(self):
        self.offline = True
        with self.assertRaises(TimeoutError):
            mailbox_counts(self.connect, self.address, "synthetic")
        with self.assertRaises(TimeoutError):
            self.api.messages_with_bodies(self.address, "synthetic")
        self.offline = False
        self.verify()
