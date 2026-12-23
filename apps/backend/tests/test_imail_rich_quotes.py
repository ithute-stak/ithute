import base64
from email.message import EmailMessage

import pytest

from app.services.webmail import _message_json
from app.services.webmail_polish import add_picture_body, sanitize_html


@pytest.mark.parametrize("mobile", [False, True])
def test_quote_round_trip(mobile):
    original = EmailMessage()
    original.set_content("Before[Picture]After")
    original.add_alternative(
        '<span style="font-weight:bold">Before</span><img src="cid:logo" width="115">'
        '<span style="font-style:italic">After</span><img src="https://tracker.invalid/p">'
        '<img src="cid:missing"><img src="data:image/jpeg;base64,AAAA"><script>alert(1)</script>',
        subtype="html",
    )
    png = base64.b64decode("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII=")
    original.get_payload()[1].add_related(png, maintype="image", subtype="png", cid="<logo>")
    raw = original.as_bytes()
    assert "quote_html" not in _message_json("1", raw)
    quote = _message_json("1", raw, include_body=True, rich_mobile=mobile)["quote_html"]
    assert "font-weight:bold" in quote and "font-style:italic" in quote
    assert 'width="115"' in quote and quote.count("<img") == 1
    assert not any(part in quote for part in ("tracker.invalid", "alert(", "cid:", "AAAA\""))
    for tag in ("div", "blockquote"):
        sent = EmailMessage()
        sent.set_content("Reply")
        add_picture_body(sent, sanitize_html(f"Reply<{tag}>{quote}</{tag}>"))
        html = sent.get_body(("html",)).get_content()
        assert html.index("Before") < html.index("cid:") < html.index("After")
        image = next(part for part in sent.walk() if part.get_content_type() == "image/png")
        assert image.get_payload(decode=True) == png
        assert "cid:" + image["Content-ID"].strip("<>") in html


def test_draft_uidplus_after_login():
    from unittest.mock import Mock
    from app.services.webmail_draft_identity import DraftVersion, verify_replacement_target

    client = Mock(capabilities=("IMAP4REV1",))
    client.response.return_value = ("UIDVALIDITY", [b"11"])
    client.uid.return_value = ("OK", [br"1 (UID 42 FLAGS (\Draft))"])
    client.capability.return_value = ("OK", [b"IMAP4rev1 UIDPLUS"])
    verify_replacement_target(client, DraftVersion(11, 42))
    client.capability.return_value = ("OK", [b"IMAP4rev1"])
    with pytest.raises(ValueError, match="UIDPLUS"):
        verify_replacement_target(client, DraftVersion(11, 42))
