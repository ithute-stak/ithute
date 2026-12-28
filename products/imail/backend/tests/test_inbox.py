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
