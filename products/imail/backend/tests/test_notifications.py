import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, patch

from fastapi import HTTPException

from ithute_imail.notifications import events, push


class Notifications(unittest.TestCase):
    def setUp(self):
        self.service = push.PushService(
            encrypt=Mock(),
            decrypt=Mock(),
            hash_token=Mock(),
            imap=Mock(),
            close_imap=Mock(),
            session_key=Mock(),
            redis=Mock(),
        )

    def test_mailbox_guards_precede_subscription_changes(self):
        body = SimpleNamespace(action="enable", address="old@example.test")
        headers = {"x-imail-push": "1"}
        credentials = Mock(return_value=("new@example.test", "temporary"))
        for extra, code in [
            ({"x-imail-account-id": "2"}, 403),
            ({"x-imail-account-request": "1"}, 403),
            ({}, 409),
        ]:
            with self.assertRaises(HTTPException) as error:
                self.service.browser_push(
                    SimpleNamespace(headers=headers | extra), body, "token", credentials
                )
            self.assertEqual(error.exception.status_code, code)
        self.service._redis.assert_not_called()

    def test_uid_reset_does_not_alert(self):
        self.assertFalse(push.arrived([1, 5, 1], [2, 10, 2]))
        self.assertFalse(push.arrived([1, 5, 1], [1, 6, 0]))
        self.assertTrue(push.arrived([1, 5, 1], [1, 6, 1]))

    def test_expired_session_is_never_queued(self):
        store = Mock()
        store.ttl.return_value = -2
        with (
            patch.object(self.service, "probe", return_value=[1, 1, 0]),
            self.assertRaises(ValueError),
        ):
            self.service.register(
                store,
                "token",
                "https://fcm.googleapis.com/wp/abcdefghijklmnop",
                ("mailbox", "test"),
            )
        store.pipeline.assert_not_called()


class BackgroundEvents(unittest.IsolatedAsyncioTestCase):
    async def test_only_one_probe_per_window_and_only_changes_publish(self):
        client = AsyncMock()
        client.get.side_effect = [None, '{"folders":[]}', '{"folders":[{"unseen":1}]}']
        client.set.side_effect = [False, True, True, True, True, True, True]
        client.xadd.return_value = "2-1"
        counts = Mock(side_effect=[[], [], [{"unseen": 2}]])
        with patch.object(events.async_redis.Redis, "from_url", return_value=client):
            stream = events.MailEventStream(
                " A@example.test ", redis_url="redis://localhost", counts=counts
            )
        for _ in range(3):
            self.assertIsNone(await stream.probe_mailbox("test"))
        client.xadd.assert_not_awaited()
        event = await stream.probe_mailbox("test")
        self.assertEqual(event["id"], "2-1")
        self.assertEqual(counts.call_count, 3)
        self.assertEqual(
            client.xadd.await_args.args[0], events.stream_key("a@example.test")
        )
        await stream.close()
        client.aclose.assert_awaited_once()

    async def test_redis_write_outage_does_not_hide_next_change(self):
        client = AsyncMock()
        address = "fixture@example.invalid"
        key = events.fingerprint_key(address)
        values = {key: '{"folders":[]}'}

        async def store(name, value, **kwargs):
            if name == key:
                values[name] = value
            return True

        client.set.side_effect = store
        client.get.side_effect = values.get
        client.xadd.side_effect = [events.redis.ConnectionError("offline"), "2-0"]
        counts = [{"name": "INBOX", "messages": 1, "unseen": 1}]
        with patch.object(events.async_redis.Redis, "from_url", return_value=client):
            stream = events.MailEventStream(
                address, redis_url="unused", counts=lambda *_: counts
            )
        self.assertIsNone(await stream.probe_mailbox("temporary"))
        self.assertEqual(values[key], '{"folders":[]}')
        event = await stream.probe_mailbox("temporary")
        self.assertEqual(event["id"], "2-0")
        self.assertEqual(event["data"], {"folders": counts})
        self.assertIsNone(await stream.probe_mailbox("temporary"))
        self.assertEqual(client.xadd.await_count, 2)
        await stream.close()

    async def test_incomplete_counts_do_not_replace_saved_snapshot(self):
        for listing, status in [
            (("NO", []), None),
            (("OK", [b'() "/" "INBOX"']), ("NO", [])),
            (("OK", [b'() "/" "INBOX"']), ("OK", [b"INBOX (MESSAGES 7)"])),
            (("OK", [b'() "/" "INBOX"']), ("OK", [b"INBOX (MESSAGES 2 UNSEEN 3)"])),
        ]:
            with self.subTest(listing=listing, status=status):
                client = AsyncMock()
                client.set.return_value = True
                client.get.return_value = (
                    '{"folders":[{"name":"INBOX","messages":7,"unseen":2}]}'
                )
                imap = Mock()
                imap.list.return_value = listing
                imap.status.return_value = status
                with patch.object(
                    events.async_redis.Redis, "from_url", return_value=client
                ):
                    stream = events.MailEventStream(
                        "fixture@example.invalid",
                        redis_url="unused",
                        counts=lambda a, p: events.mailbox_counts(
                            lambda *_: imap, a, p
                        ),
                    )
                self.assertIsNone(await stream.probe_mailbox("temporary"))
                client.xadd.assert_not_awaited()
                self.assertEqual(client.set.await_count, 1)
                imap.logout.assert_called_once()
                await stream.close()

    async def test_probe_recovers_exact_lost_acknowledgement_without_republishing(self):
        client = AsyncMock()
        address = "one@example.invalid"
        fingerprint = events.fingerprint_key(address)
        values = {fingerprint: '{"folders":[]}'}
        stored = []

        async def set_value(key, value, **kwargs):
            if key == fingerprint:
                values[key] = value
            return True

        async def append(key, fields, **kwargs):
            self.assertEqual(key, events.stream_key(address))
            stored.append(("3-1", dict(fields)))
            raise events.redis.TimeoutError("acknowledgement lost")

        client.get.side_effect = values.get
        client.set.side_effect = set_value
        client.xadd.side_effect = append
        client.xrevrange.return_value = stored
        with patch.object(events.async_redis.Redis, "from_url", return_value=client):
            stream = events.MailEventStream(
                address,
                redis_url="unused",
                counts=lambda *_: [{"name": "INBOX", "messages": 1, "unseen": 1}],
            )
        event = await stream.probe_mailbox("sensitive-fixture")
        self.assertEqual(event["id"], "3-1")
        self.assertIsNone(await stream.probe_mailbox("sensitive-fixture"))
        self.assertEqual(len(stored), 1)
        self.assertNotIn("sensitive-fixture", str(stored))
        client.xrevrange.assert_awaited_once_with(events.stream_key(address), count=1)
        await stream.close()

    async def test_unrelated_stream_tail_does_not_confirm_lost_write(self):
        client = AsyncMock()
        client.set.return_value = True
        client.get.return_value = '{"folders":[]}'
        client.xadd.side_effect = events.redis.TimeoutError("outage")
        client.xrevrange.return_value = [
            ("1-1", {"type": "mailbox.changed", "data": "{}"})
        ]
        with patch.object(events.async_redis.Redis, "from_url", return_value=client):
            stream = events.MailEventStream(
                "two@example.invalid",
                redis_url="unused",
                counts=lambda *_: [{"name": "INBOX", "messages": 1, "unseen": 1}],
            )
        self.assertIsNone(await stream.probe_mailbox("temporary"))
        self.assertEqual(client.set.await_count, 1)
        await stream.close()
