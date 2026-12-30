"""Offline, synthetic Maildir++ and attachment recovery. No live mail transport."""

import base64
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from email import policy
from email.message import EmailMessage
from email.parser import BytesParser
from hashlib import sha256
import os
from pathlib import Path
from threading import Barrier
import unittest
from uuid import uuid4

from ithute_imail.standalone.maildir_recovery import (
    FileV1,
    MaildirV1,
    OwnerV1,
    rehearse,
)
from ithute_imail.standalone.runtime import MailboxArchive


class MaildirRecovery(unittest.TestCase):
    def setUp(self):
        self.codec = MailboxArchive(base64.urlsafe_b64encode(os.urandom(32)))
        self.owner = OwnerV1(uuid4(), uuid4(), uuid4(), uuid4())
        self.data = {}
        self.attachments = {}
        for i, prefix in enumerate(("", ".Orders/")):
            self.data[prefix + "dovecot-uidlist"] = (
                f"3 V{512+i} N3\n1 :one\n2 :two\n".encode()
            )
            for j, leaf in enumerate(("cur/one:2,S", "new/two")):
                path = prefix + leaf
                raw = EmailMessage(policy=policy.SMTP)
                raw["Subject"] = f"Fixture {i}/{j}"
                raw.set_content("Synthetic private body")
                raw.add_alternative("<p>Alternative</p>", subtype="html")
                payload = bytes((i, j)) + bytes(range(256)) * 257
                raw.add_attachment(
                    payload,
                    maintype="application",
                    subtype="octet-stream",
                    filename="test.bin",
                )
                self.data[path] = raw.as_bytes()
                self.attachments[path] = payload
        files = tuple(
            FileV1(name, len(data), 1700000000000000000 + i, sha256(data).digest())
            for i, (name, data) in enumerate(self.data.items())
        )
        self.review = MaildirV1(self.owner, uuid4(), ("", ".Orders"), files)
        self.entries = tuple(
            (
                item.name,
                self.codec.seal(self.review.identity(item), self.data[item.name]),
            )
            for item in files
        )

    def test_race_replay_and_multipart_bytes(self):
        gate = Barrier(2)
        with rehearse(self.review) as trial:
            root = Path(trial.home) / "Maildir"
            self.assertEqual(
                trial.stage(self.owner, self.codec, self.entries),
                dict(messages=4, files=6, matched=0, inserted=0),
            )
            self.assertFalse(root.exists())

            def attempt(_):
                gate.wait(timeout=10)
                return trial.stage(
                    self.owner, self.codec, reversed(self.entries), apply=True
                )

            with ThreadPoolExecutor(2) as workers:
                results = list(workers.map(attempt, range(2)))
            self.assertEqual(
                sorted((r["matched"], r["inserted"]) for r in results), [(0, 6), (6, 0)]
            )
            for entry in self.review.files:
                file = root / entry.name
                self.assertEqual(file.stat().st_mtime_ns, entry.modified_ns)
                self.assertEqual(file.read_bytes(), self.data[entry.name])
                if entry.name in self.attachments:
                    parsed = BytesParser(policy=policy.default).parsebytes(
                        file.read_bytes()
                    )
                    self.assertEqual(
                        parsed.get_body(("plain",)).get_content().strip(),
                        "Synthetic private body",
                    )
                    self.assertEqual(
                        parsed.get_body(("html",)).get_content().strip(),
                        "<p>Alternative</p>",
                    )
                    (part,) = parsed.iter_attachments()
                    self.assertEqual(part.get_filename(), "test.bin")
                    self.assertEqual(
                        part.get_payload(decode=True), self.attachments[entry.name]
                    )
        self.assertFalse(root.parent.exists())
        with self.assertRaises(ValueError):
            trial.stage(self.owner, self.codec, self.entries, apply=True)

    def test_wrong_owner_and_capture(self):
        for key in ("mailbox", "creator", "tenant", "domain"):
            other = replace(self.owner, **{key: uuid4()})
            with rehearse(self.review) as trial:
                with self.assertRaises(ValueError):
                    trial.stage(other, self.codec, self.entries, apply=True)
            with rehearse(replace(self.review, owner=other)) as trial:
                with self.assertRaises(ValueError):
                    trial.stage(other, self.codec, self.entries, apply=True)
        with rehearse(replace(self.review, capture=uuid4())) as trial:
            with self.assertRaises(ValueError):
                trial.stage(self.owner, self.codec, self.entries, apply=True)
        self.assertNotIn(str(self.owner.tenant), repr(self.review))

    def test_late_damage_aborts_and_replay_revalidates(self):
        entry = self.review.files[-1]
        damaged = self.codec.seal(self.review.identity(entry), b"!" * entry.size)

        def interrupted():
            yield from self.entries[:-1]
            raise OSError("fixture interruption")

        with rehearse(self.review) as trial:
            root = Path(trial.home)
            with self.assertRaises(OSError):
                trial.stage(self.owner, self.codec, interrupted(), apply=True)
            self.assertEqual(list(root.iterdir()), [])
            for existing in (False, True):
                for items in (
                    self.entries[:-1],
                    self.entries + self.entries[:1],
                    self.entries[:-1] + ((entry.name, damaged),),
                    self.entries[:-1] + ((entry.name, self.entries[0][1]),),
                    self.entries + (("../wrong", b""),),
                ):
                    with self.assertRaises(ValueError):
                        trial.stage(self.owner, self.codec, items, apply=True)
                with self.assertRaises(ValueError):
                    trial.stage(
                        self.owner,
                        MailboxArchive(base64.urlsafe_b64encode(os.urandom(32))),
                        self.entries,
                        apply=True,
                    )
                self.assertEqual(len(list(root.iterdir())), int(existing))
                self.assertEqual(
                    trial.stage(self.owner, self.codec, self.entries, apply=True)[
                        "inserted"
                    ],
                    0 if existing else 6,
                )

    def test_unsafe_inventory(self):
        first, *rest = self.review.files
        for name in (
            "../escape",
            "/absolute",
            "cur/../file",
            "tmp/partial",
            "cur//two",
            "cur/one:2,F",
            "mail.conf",
            "new/a\\b",
        ):
            with self.assertRaises(ValueError):
                with rehearse(
                    replace(self.review, files=(replace(first, name=name), *rest))
                ):
                    self.fail("unsafe path")
        for candidate in (
            replace(self.review, files=tuple(rest)),
            replace(self.review, folders=("", ".A/../../escape")),
            replace(self.review, files=self.review.files + (first,)),
        ):
            with self.assertRaises(ValueError):
                with rehearse(candidate):
                    self.fail("unsafe manifest")

    def test_no_repair_of_partial_or_changed_target(self):
        for mode in (
            "missing",
            "wrong",
            "link",
            "extra",
            "hardlink",
            "date",
            "occupied",
        ):
            with self.subTest(mode=mode), rehearse(self.review) as trial:
                root = Path(trial.home) / "Maildir"
                path = root / "new/two"
                if mode == "occupied":
                    root.mkdir()
                else:
                    trial.stage(self.owner, self.codec, self.entries, apply=True)
                    if mode == "missing":
                        path.unlink()
                    if mode == "wrong":
                        path.write_bytes(b"conflict")
                    if mode == "link":
                        path.unlink()
                        path.symlink_to(root / "cur/one:2,S")
                    if mode == "hardlink":
                        os.link(path, root.parent / "alias")
                    if mode == "extra":
                        (root / "tmp/partial").touch()
                    if mode == "date":
                        os.utime(path, ns=(1, 1))
                for apply in (False, True):
                    with self.assertRaises(ValueError):
                        trial.stage(self.owner, self.codec, self.entries, apply=apply)
                if mode == "wrong":
                    self.assertEqual(path.read_bytes(), b"conflict")
