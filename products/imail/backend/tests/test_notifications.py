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
