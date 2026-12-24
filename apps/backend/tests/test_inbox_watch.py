import asyncio
from unittest.mock import MagicMock, patch

from app.services import inbox_watch as watch


def test_shared_watch_detects_delivery_and_stops_on_last_disconnect():
    async def run():
        client = MagicMock()
        client.status.side_effect = [
            ("OK", [b"INBOX (UIDNEXT 3 MESSAGES 2 UNSEEN 1)"]),
            ("OK", [b"INBOX (UIDNEXT 3 MESSAGES 2 UNSEEN 1)"]),
            ("OK", [b"INBOX (UIDNEXT 4 MESSAGES 3 UNSEEN 2)"]),
        ]
        with patch.object(watch, "_imap", return_value=client) as login, \
                patch.object(watch, "publish_mail_event", return_value="1-1") as publish, \
                patch.object(watch, "_close_imap") as close:
            with watch.watch_inbox("QA@example.org", "test"):
                with watch.watch_inbox("qa@example.org", "test"):
                    task, stop, listeners = watch._watches["qa@example.org"]
                    assert len(listeners) == 2
                assert not stop.is_set()
                async def delivered():
                    while publish.call_count < 2:
                        await asyncio.sleep(0.01)
                await asyncio.wait_for(delivered(), 1.8)
                assert client.status.call_count == 3
                publish.assert_called_with("qa@example.org", "inbox.changed")
            await asyncio.wait_for(task, 1)
            assert not watch._watches
            login.assert_called_once()
            close.assert_called_once_with(client)

    asyncio.run(run())
