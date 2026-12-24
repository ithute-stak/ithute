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
        ("OK", [b"1 2"]),
        ("OK", [b"1 2 3"]),
        ("OK", [(b"2 (UID 2 FLAGS ()", b"full")]),
    ]
    with patch.object(webmail, "_imap", return_value=client), patch.object(
        webmail, "_message_json", side_effect=lambda uid, raw, meta: {"uid": uid, "raw": raw}
    ):
        page = webmail.messages("qa@example.org", "test", live=True)
    assert [(row["uid"], row["raw"], row["seen"]) for row in page["items"]] == [
        ("3", b"three", True), ("2", b"full", False), ("1", b"one", False)]
    assert page["counts"] == [{"name": "INBOX", "messages": 3, "unseen": 2}]
    assert client.uid.call_args_list[1].args == ("fetch", "3,2,1", "(UID FLAGS BODY.PEEK[]<0.65536>)")
    client.uid.assert_called_with("fetch", "2", "(BODY.PEEK[] FLAGS)")


def test_live_page_catches_mid_burst_totals_and_reuses_retained_literals():
    from app.services import webmail

    client = MagicMock()
    counts = [{"name": "INBOX", "messages": 143, "unseen": 142}]
    ids = lambda n: [str(i) for i in range(n, 0, -1)]
    all_ids = lambda n: ("OK", [" ".join(reversed(ids(n))).encode()])
    client.uid.side_effect = [
        all_ids(154), all_ids(153), all_ids(157),
        all_ids(157), all_ids(156), all_ids(157),
    ]
    with patch("time.sleep"), patch.object(webmail, "_peek_page",
            side_effect=lambda client, keys: {key: (b"raw", b"flags") for key in keys}) as peek:
        current, batch, unseen = webmail._live_inbox_page(client, ids(152), counts, 0, 50)
    assert current == ids(157)
    assert counts[0] == {"name": "INBOX", "messages": 157, "unseen": 156}
    assert set(batch) == set(current[:50])
    assert "157" not in unseen
    assert peek.call_args_list[1].args[1] == ["157", "156", "155"]


def test_live_page_never_returns_inconsistent_totals_under_sustained_churn():
    import pytest
    from app.services import webmail

    client = MagicMock()
    client.uid.side_effect = [("OK", [str(n).encode()]) for n in range(1, 13)]
    with patch("time.sleep"), patch.object(webmail, "_peek_page", return_value={}), \
            pytest.raises(webmail.WebmailError, match="changed during refresh"):
        webmail._live_inbox_page(client, ["1"], [{"name": "INBOX", "messages": 1}], 0, 50)
    assert client.uid.call_count == 11
