"""The search boundary must keep returning the same IMAP arguments after extraction."""
import pytest

from app.services.mail_search import filter_attachment_rows, message_timestamp, search_args


@pytest.mark.parametrize(("query", "criteria"), [
    ("", ("ALL",)),
    ('from:alice to:bob cc:carol subject:"Late rent"',
     ("FROM", '"alice"', "TO", '"bob"', "CC", '"carol"', "SUBJECT", '"Late rent"')),
    ("is:unread is:starred", ("UNSEEN", "FLAGGED")),
    ("is:read -is:flagged", ("SEEN", "UNFLAGGED")),
    ("after:2024-02-29 before:2024-03-01", ("SINCE", "29-Feb-2024", "BEFORE", "01-Mar-2024")),
    ("after:2025-02-29", ("TEXT", '"after:2025-02-29"')),
    ('"two words" receipt', ("TEXT", '"two words"', "TEXT", '"receipt"')),
])
def test_search_criteria(query, criteria):
    assert search_args(query) == criteria


def test_attachment_filter_preserves_order_and_missing_metadata():
    rows = [{}, {"attachments": ["invoice.pdf"]}, {"attachments": []}]
    assert filter_attachment_rows(rows, "has:attachment") == [rows[1]]
    assert filter_attachment_rows(rows, "-has:attachment") == [rows[0], rows[2]]
    assert filter_attachment_rows(rows, "invoice") == rows


def test_timestamp_uses_the_message_offset_and_handles_bad_dates():
    stamp = message_timestamp("Thu, 17 Dec 2026 12:00:00 +0200")
    assert stamp > 0
    assert stamp == message_timestamp("Thu, 17 Dec 2026 10:00:00 +0000")
    assert message_timestamp("invalid") == 0.0


def test_legacy_exports_share_the_product_implementation():
    from ithute_imail import search

    from app.services import mail_search

    for name in search.__all__:
        assert getattr(mail_search, name) is getattr(search, name)


def test_literal_mailboxes_keep_operators_as_text(monkeypatch):
    from unittest.mock import Mock

    from app.services import external_webmail, webmail

    for service, operation, args in (
        (webmail, webmail.messages, ("address", "password")),
        (webmail, webmail.messages_with_bodies, ("address", "password")),
        (external_webmail, external_webmail.messages, (None,)),
    ):
        client = Mock()
        client.uid.return_value = ("OK", [b""])
        monkeypatch.setattr(service, "_imap", Mock(return_value=client))
        monkeypatch.setattr(service, "_select", Mock())
        result = operation(*args, query="  from:alice  ")
        client.uid.assert_called_once_with("search", None, "TEXT", '"from:alice"')
        assert result["query"] == "from:alice"
        assert result["items"] == []


def test_connected_search_filters_before_pagination(monkeypatch):
    from unittest.mock import Mock

    from app.services import connected_mail

    client = Mock()
    client.uid.return_value = ("OK", [b"1 2 3 4"])
    monkeypatch.setattr(connected_mail, "_imap", Mock(return_value=client))
    monkeypatch.setattr(connected_mail, "_select", Mock())
    monkeypatch.setattr(connected_mail, "_fetch_raw", Mock(return_value=(b"", b"")))
    monkeypatch.setattr(
        connected_mail, "_message_json",
        lambda uid, *_: {"uid": uid, "attachments": ["a"] if uid in ("1", "3") else []},
    )
    result = connected_mail.messages(None, query="from:alice has:attachment", limit=1, offset=1)
    client.uid.assert_called_once_with("search", None, "FROM", '"alice"')
    assert result["total"] == 2
    assert result["items"] == [{"uid": "1", "attachments": ["a"]}]
    client.logout.assert_called_once()


def test_connected_search_api_contract(client, monkeypatch):
    from unittest.mock import Mock

    from app.api.v1 import webmail_connected_accounts as api
    from app.services import connected_mail

    monkeypatch.setattr(api, "_hosted_identity", Mock(return_value=(object(), "test")))
    monkeypatch.setattr(api, "_account", Mock(return_value=object()))
    monkeypatch.setattr(api, "config_for_account", Mock(return_value=object()))
    imap = Mock()
    imap.uid.return_value = ("OK", [b""])
    monkeypatch.setattr(connected_mail, "_imap", Mock(return_value=imap))
    monkeypatch.setattr(connected_mail, "_select", Mock())

    path = "/api/v1/webmail/connected-accounts/12345678-1234-1234-1234-123456789abc/messages"
    query = "from:alice is:unread"
    response = client.get(path, params={"q": query, "limit": 7, "offset": 2})
    assert response.status_code == 200
    assert response.json() == {
        "items": [], "total": 0, "folder": "INBOX", "limit": 7, "offset": 2, "query": query,
    }
    assert client.get(path, params={"q": "x" * 1001}).status_code == 422
    imap.uid.assert_called_once_with("search", None, "FROM", '"alice"', "UNSEEN")
