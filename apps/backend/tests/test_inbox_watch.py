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
            ("OK", [b"INBOX (UIDNEXT 53 MESSAGES 52 UNSEEN 51)"]),
            ("OK", [b"INBOX (UIDNEXT 53 MESSAGES 52 UNSEEN 51)"]),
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
                assert client.status.call_count == 5
                assert publish.call_count == 2
                publish.assert_called_with("qa@example.org", "inbox.changed")
            await asyncio.wait_for(task, 1)
            assert not watch._watches
            login.assert_called_once()
            close.assert_called_once_with(client)

    asyncio.run(run())


def test_live_page_preserves_order_and_falls_back_for_truncated_literals():
    from app.services import webmail

    client = MagicMock()
    client.select.return_value = ("OK", [b"3"])
    client.list.return_value = ("OK", [b'() "/" "INBOX"'])
    client.status.return_value = ("OK", [b"INBOX (MESSAGES 3 UNSEEN 2)"])
    client.uid.side_effect = [
        ("OK", [b"1 2 3"]),
        ("OK", [(b"1 (UID 1 FLAGS ()", b"one"), b")",
                (b"2 (UID 2 FLAGS ()", b"x" * 65536),
                (b"3 (UID 3 FLAGS (\\Seen)", b"three")]),
        ("OK", [(b"2 (UID 2 FLAGS ()", b"full")]),
    ]
    with patch.object(webmail, "_imap", return_value=client), patch.object(
        webmail, "_message_json", side_effect=lambda uid, raw, meta: (uid, raw)
    ):
        page = webmail.messages("qa@example.org", "test", live=True)
    assert page["items"] == [("3", b"three"), ("2", b"full"), ("1", b"one")]
    assert page["counts"] == [{"name": "INBOX", "messages": 3, "unseen": 2}]
    assert client.uid.call_args_list[1].args == ("fetch", "3,2,1", "(UID FLAGS BODY.PEEK[]<0.65536>)")
    client.uid.assert_called_with("fetch", "2", "(BODY.PEEK[] FLAGS)")
