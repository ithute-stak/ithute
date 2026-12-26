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
                    task, stop, listeners, _ = watch._watches["qa@example.org"]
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
        all_ids(154), all_ids(154), all_ids(153), all_ids(157),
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
    # Replacements are not pure deliveries: no previous page is safe.
    client.uid.side_effect = [("OK", [str(n).encode()]) for n in range(1, 9)]
    with patch("time.monotonic", side_effect=[0] + [2] * 10), patch.object(webmail, "_peek_page", return_value={}), \
            pytest.raises(webmail.WebmailError, match="changed during refresh"):
        webmail._live_inbox_page(client, ["1"], [{"name": "INBOX", "messages": 1}], 0, 50)
    assert client.uid.call_count == 8


def test_continuous_delivery_freezes_verified_page_and_excludes_later_unread():
    from app.services import webmail

    client = MagicMock()
    counts = [{"name": "INBOX", "messages": 307, "unseen": 306}]
    ids = [str(n) for n in range(307, 0, -1)]
    # One delivery during each search. The final prefix must not affect
    # either the returned rows or the mailbox-wide unread count.
    def deliver(command, charset, key):
        nonlocal last
        last += 1
        start = 2 if key == "UNSEEN" else 1
        return "OK", [" ".join(map(str, range(start, last + 1))).encode()]

    last = 307
    client.uid.side_effect = deliver
    with patch("time.sleep"), patch.object(webmail, "_peek_page",
            side_effect=lambda client, keys: {key: (b"raw", b"flags") for key in keys}):
        current, batch, unseen = webmail._live_inbox_page(client, ids, counts, 0, 50)
    assert len(current) == last - 2
    assert set(batch) == set(current[:50])
    assert unseen == set(current) - {"1"}
    assert counts[0] == {"name": "INBOX", "messages": len(current), "unseen": len(current) - 1}
    assert client.uid.call_count <= 44


def test_live_inbox_finishes_hundred_arrivals_without_downloading_every_shift():
    from app.services import webmail

    def response(n):
        return "OK", [" ".join(map(str, range(1, n + 1))).encode()]

    client = MagicMock()
    client.uid.side_effect = [response(n) for n in (320, 336, 359, 382, 405, 407, 407, 406, 407)]
    counts = [{"name": "INBOX", "messages": 307}]
    with patch("time.sleep"), patch.object(webmail, "_peek_page", return_value={}) as peek:
        current, _, unseen = webmail._live_inbox_page(
            client, [str(n) for n in range(307, 0, -1)], counts, 0, 50)
    assert len(current) == 407 and len(unseen) == 406
    assert counts[0]["unseen"] == 406
    assert peek.call_count == 2


def test_continuous_inbox_does_not_wait_for_quiet():
    from app.services import webmail
    client = MagicMock()
    client.uid.side_effect = [("OK", [b"2 3 4"]), ("OK", [b"1 2 3 4"])]
    counts = [{"name": "INBOX", "messages": 2}]
    with patch("time.sleep") as sleep, patch.object(webmail, "_peek_page", return_value={}):
        ids, _, unread = webmail._live_inbox_page(
            client, ["3", "2", "1"], counts, 0, 50, continuous=True)
    sleep.assert_not_called()
    assert ids == ["3", "2", "1"] and unread == {"2", "3"}
    assert counts[0] == {"name": "INBOX", "messages": 3, "unseen": 2}


def test_watch_shares_only_latest_private_page_and_publishes_only_hints():
    async def run():
        client = MagicMock()
        client.status.return_value = ("OK", [b"INBOX (MESSAGES 1)"])
        with patch.object(watch, "_imap", return_value=client) as login, \
                patch.object(watch, "_snapshot", return_value="private"), \
                patch.object(watch, "publish_mail_event", return_value="1-1") as publish:
            with watch.watch_inbox("test@example.org", "test", pages=True) as first, \
                    watch.watch_inbox("test@example.org", "test", pages=True) as second:
                task = next(iter(watch._watches.values()))[0]
                assert await asyncio.wait_for(first.get(), 1) == "private"
                watch._offer(second, "newer")
                assert second.get_nowait() == "newer" and second.empty()
            await asyncio.wait_for(task, 1)
            login.assert_called_once()
            publish.assert_called_once_with("test@example.org", "inbox.changed")
            assert not watch._watches

    asyncio.run(run())


def test_overlapping_pages_reuse_only_matching_literals_and_refresh_all_flags():
    from app.services import webmail

    old = {"uid": "7", "subject": "same", "seen": False, "draft": True, "answered": True}
    previous = {"7": (b"mail", old)}
    with patch.object(webmail, "_message_json", return_value={"subject": "different"}) as parse:
        current = webmail._summary_row("7", b"mail", b"FLAGS (\\Seen \\Flagged)", previous)
        assert current["seen"] and current["flagged"]
        assert not current["draft"] and not current["answered"]
        assert old["draft"] and not old["seen"]
        parse.assert_not_called()
        assert webmail._summary_row("7", b"other", b"", previous)["subject"] == "different"
        parse.assert_called_once_with("7", b"other", b"")


def test_burst_reuses_folder_scan_but_refreshes_unread_and_expires():
    import json
    from app.services import webmail

    client = MagicMock()
    client.select.return_value = ("OK", [b"1"])
    client.uid.side_effect = [("OK", [x]) for x in
                              (b"1", b"", b"1", b"1 2", b"2", b"1 2", b"1 2", b"1 2", b"1 2")]
    folders = {}
    with patch("app.services.webmail_polish.mailbox_totals", side_effect=[
        [{"name": "INBOX", "messages": 1, "unseen": 0}, {"name": "Sent", "messages": n}] for n in (3, 4)
    ]) as scan, patch.object(webmail, "_peek_page", side_effect=lambda c, ids: {
        uid: (b"mail", b"") for uid in ids
    }), patch.object(webmail, "_message_json", side_effect=lambda uid, *_: {"uid": uid}):
        def read():
            return json.loads(watch._snapshot(client, "qa@example.org", {}, folders))["counts"]

        assert read()[0]["unseen"] == 0
        assert read()[0] == {"name": "INBOX", "messages": 2, "unseen": 1}
        assert scan.call_count == 1 and folders["pending"]
        folders["expires"] = 0
        final = read()
        assert final[0]["unseen"] == 2 and final[1]["messages"] == 4
        assert scan.call_count == 2 and not folders["pending"]


def test_sent_append_pushes_private_page_without_false_inbox_hint():
    async def run():
        client = MagicMock()
        client.status.side_effect = lambda folder, _: ("OK", [b"inbox" if folder == "INBOX" else status[0]])
        status = [b"Sent (UIDNEXT 3)"]
        with patch.object(watch, "_imap", return_value=client) as login, \
                patch.object(watch, "_snapshot", side_effect=["first", "updated"]) as read, \
                patch.object(watch, "publish_mail_event", return_value="1-1") as publish:
            with watch.watch_inbox("test@example.org", "test", sent=True) as pc, \
                    watch.watch_inbox("test@example.org", "test", sent=True) as mobile:
                task = next(iter(watch._watches.values()))[0]
                for queue in (pc, mobile):
                    assert await asyncio.wait_for(queue.get(), 1) == "first"
                status[0] = b"Sent (UIDNEXT 4)"
                for queue in (pc, mobile):
                    assert await asyncio.wait_for(queue.get(), 1) == "updated"
                assert all(call.args[-1] == "Sent" for call in read.call_args_list)
            await asyncio.wait_for(task, 1)
            login.assert_called_once()
            publish.assert_called_once_with("test@example.org", "inbox.changed")

    asyncio.run(run())


def test_private_watch_isolated_by_credentials_and_folder():
    async def run():
        with watch.watch_inbox("qa@example.org", "a", sent=True), \
                watch.watch_inbox("qa@example.org", "a", pages=True), \
                watch.watch_inbox("qa@example.org", "b", sent=True):
            tasks = [entry[0] for entry in watch._watches.values()]
            assert len(tasks) == 3
        await asyncio.gather(*tasks)
        assert not watch._watches

    asyncio.run(run())
