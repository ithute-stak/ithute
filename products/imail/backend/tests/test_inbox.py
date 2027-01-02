import unittest
from ithute_imail.inbox.sync import PageSync, _peek_page


class Box:
    def __init__(self, n, burst):
        self.n = n
        self.burst = burst
        self.calls = []

    def uid(self, cmd, *args):
        if cmd == "fetch":
            ids = args[0].split(",")
            self.calls.append(("fetch", len(ids)))
            return "OK", [
                (("UID %s FLAGS ()" % i).encode(), b"Subject: local\r\n\r\ntext")
                for i in ids
            ]
        self.calls.append(args[-1])
        if args[-1] == "UNSEEN" and self.burst:
            self.n += self.burst
            self.burst = 0
        return "OK", [" ".join(map(str, range(1, self.n + 1))).encode()]


class InboxTests(unittest.TestCase):
    def test_continuous_snapshot_and_next_hint(self):
        sync = PageSync()
        for burst in (0, 5, 50, 200, 500):
            with self.subTest(burst=burst):
                box = Box(50, burst)
                counts = [dict(name="INBOX", messages=50)]
                for total in (50, 50 + burst):
                    box.calls.clear()
                    expected = list(map(str, range(total, 0, -1)))
                    ids, batch, unseen = sync._live_inbox_page(
                        box, expected.copy(), counts, 0, 50, continuous=True
                    )
                    self.assertEqual(ids, expected)
                    self.assertEqual(set(batch), set(expected[:50]))
                    self.assertEqual(set(unseen), set(expected))
                    self.assertEqual(counts[0]["unseen"], total)
                    self.assertEqual(box.calls, [("fetch", 50), "UNSEEN", "ALL"])

    def test_truncated_literals_need_full_read(self):
        class Partial:
            def uid(self, *args):
                return "OK", [
                    (b"UID 1 FLAGS ()", b"x" * 65536),
                    (b"UID 2 FLAGS ()", b"complete"),
                ]

        self.assertEqual(list(_peek_page(Partial(), ["1", "2"])), ["2"])

    def test_ambiguous_or_incomplete_uid_requires_individual_read(self):
        class Mixed:
            def uid(self, *args):
                return "OK", [
                    (b"UID 2 FLAGS ()", b"first"),
                    (b"UID 2 FLAGS ()", b"second"),
                    (b"UID 3 FLAGS ()", None),
                    (None, b"bad metadata"),
                    (b"UID 4 FLAGS () UID 5", b"ambiguous"),
                    (b"UID 8 FLAGS ()", b"outside"),
                    (b"UID 1 FLAGS (\\Seen)", b"complete"),
                ]

        self.assertEqual(
            _peek_page(Mixed(), ["1", "2", "3", "4", "5"]),
            {"1": (b"complete", b"UID 1 FLAGS (\\Seen)")},
        )

    def test_standalone_batch_stays_within_selected_mailbox(self):
        from concurrent.futures import ThreadPoolExecutor
        from dataclasses import replace
        from imaplib import IMAP4
        from unittest.mock import Mock
        from ithute_imail.inbox.hosted import HostedMailbox, _fetch_raw, _select

        class Store:
            def __init__(self, owner, password):
                self.owner = owner
                self.fetches = []
                self.closed = False

            def select(self, name, readonly):
                assert name == "INBOX" and readonly
                return "OK", [b"257"]

            def uid(self, action, ids, query):
                if action == "search":
                    return "OK", [" ".join(map(str, range(1, 258))).encode()]

                def literal(uid):
                    return (
                        f"{uid} (UID {uid} FLAGS ())".encode(),
                        f"{self.owner}-{uid}".encode(),
                    )

                assert action == "fetch"
                self.fetches.append(ids)
                if query == "(BODY.PEEK[] FLAGS)":
                    return "OK", [literal(ids)]
                assert query == "(UID FLAGS BODY.PEEK[]<0.65536>)"
                if self.owner == "unsupported":
                    raise IMAP4.error("No partial fetch")
                # One missing literal and one at the byte limit, in different pages.
                return "OK", [
                    (literal(uid)[0], b"x" * 65536) if uid == "220" else literal(uid)
                    for uid in reversed(ids.split(","))
                    if uid != "48"
                ]

        def walk(owner):
            opened = []

            def connect(*args):
                opened.append(Store(*args))
                return opened[-1]

            def render(uid, raw, flags):
                self.assertEqual(raw, f"{owner}-{uid}".encode())
                return uid

            unused = Mock(side_effect=AssertionError("Unexpected side effect"))
            client = HostedMailbox(
                connect,
                lambda c: setattr(c, "closed", True),
                _select,
                _fetch_raw,
                unused,
                render,
                _peek_page,
                unused,
                unused,
                unused,
                batch_page_reads=True,
            )
            result = []
            for offset in (0, 100, 200, 300):
                page = client.messages(owner, "fixture", offset=offset, limit=100)
                self.assertEqual((page["total"], page["skipped"]), (257, 0))
                result.extend(page["items"])
            self.assertEqual(result, list(map(str, range(257, 0, -1))))
            self.assertEqual([len(c.fetches) for c in opened], [2, 1, 2, 0])
            self.assertEqual(opened[0].fetches[1], "220")
            self.assertEqual(opened[2].fetches[1], "48")
            # A host adapter without opt-in still receives individual reads.
            replace(client, batch_page_reads=False).messages(owner, "fixture", limit=2)
            self.assertEqual(opened[-1].fetches, ["257", "256"])
            client.messages(owner, "fixture", offset=256, limit=100)
            self.assertEqual(opened[-1].fetches, ["1"])
            self.assertTrue(all(c.closed for c in opened))
            unused.assert_not_called()
            return client

        with ThreadPoolExecutor(max_workers=2) as workers:
            client, _ = list(workers.map(walk, ("one", "two")))
        fallback = replace(client, message_json=lambda uid, raw, meta: raw)
        self.assertEqual(
            fallback.messages("unsupported", "fixture", limit=2)["items"],
            [b"unsupported-257", b"unsupported-256"],
        )
