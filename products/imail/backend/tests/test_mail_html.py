"""Exercise public rendering paths without contacting mail or image servers."""

import base64
from concurrent.futures import ThreadPoolExecutor
from email.message import EmailMessage
from types import SimpleNamespace
from unittest import TestCase

from ithute_imail.compose import markup
from ithute_imail.errors import WebmailError
from ithute_imail.inbox import content, reader

PNG = "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII="
IMAGE = f'<img src="data:image/png;base64,{PNG}">'


def message(body):
    mail = EmailMessage()
    mail.set_content(body, subtype="html")
    return mail


def web_reader():
    return content.bind(
        EXTERNAL_COOKIE="external",
        ExternalWebmailError=WebmailError,
        WebmailError=WebmailError,
        _mail_images=reader._mail_images,
        settings=SimpleNamespace(webmail_session_cookie_name="hosted"),
        _fetch_raw=None,
        _imap=None,
        _select=None,
        external_fetch_raw=None,
        external_imap=None,
        external_select=None,
        session_config=None,
        session_credentials=None,
    )._html_body


class MailHTML(TestCase):
    def test_compose_and_signature_links_and_formatting(self):
        source = (
            '<a href="https://example.test/a?b=1&amp;c=2">go</a>'
            '<a href="mailto:a@example.test">mail</a>'
            '<a href="data:text/plain,hello">text</a>'
            '<b style="color:rgb(1,2,3);position:fixed">Name</b>' + IMAGE
        )
        for render in (markup.sanitize_html, markup.sanitize_signature_html):
            result = render(source)
            self.assertIn('href="https://example.test/a?b=1&amp;c=2"', result)
            self.assertIn('href="mailto:a@example.test"', result)
            self.assertIn(IMAGE, result)
            self.assertNotIn("data:text", result)
            self.assertNotIn("position", result)
            self.assertEqual(render(result), result)
        self.assertIn("color:#010203", markup.sanitize_html(source))
        self.assertNotIn("style=", markup.sanitize_signature_html(source))

    def test_invalid_or_excess_inline_attachments_fail_closed(self):
        with self.assertRaisesRegex(WebmailError, "Invalid inline picture"):
            markup.sanitize_html('<img src="data:image/png;base64,AAAA">')
        with self.assertRaisesRegex(WebmailError, "Too many inline pictures"):
            markup.sanitize_html(IMAGE * 9)

    def test_picture_budgets_are_per_message(self):
        with ThreadPoolExecutor(max_workers=4) as pool:
            for value in pool.map(markup.sanitize_html, [IMAGE * 8] * 12):
                self.assertEqual(value.count("data:image/"), 8)

    def test_remote_images_require_opt_in_and_fallback_is_escaped(self):
        render = web_reader()
        mail = message(
            '<img src="https://example.test/x" alt="&lt;b&gt;safe&lt;/b&gt;">'
            '<img src="//example.test/implicit">' + IMAGE
        )
        hidden, has_html, blocked, total = render(mail.as_bytes())
        self.assertEqual((has_html, blocked, total), (True, 1, 1))
        self.assertNotIn("<img", hidden)
        self.assertIn("&lt;b&gt;safe&lt;/b&gt;", hidden)
        shown, _, blocked, total = render(mail.as_bytes(), show_images=True)
        self.assertEqual((blocked, total), (0, 1))
        self.assertEqual(shown.count("<img"), 1)
        self.assertIn('src="https://example.test/x"', shown)
        self.assertNotIn("implicit", shown)

    def test_only_matching_raster_content_ids_are_embedded(self):
        mail = message('<img src="cid:logo"><img src="cid:unknown" alt="missing">')
        mail.add_related(
            base64.b64decode(PNG), maintype="image", subtype="png", cid="<logo>"
        )
        body, _, _, total = web_reader()(mail.as_bytes())
        self.assertIn(IMAGE, body)
        self.assertIn("missing", body)
        self.assertNotIn("cid:", body)
        self.assertEqual(total, 0)

    def test_readers_preserve_their_separate_policies(self):
        mail = message(
            '<p style="color:#fff;background-color:url(https://example.test/x)" onclick="bad()">note</p>'
            '<a href="https://example.test/action"></a><img src="cid:logo">'
            "<script>hidden()</script>"
        )
        plain = reader._html_body(mail)
        mobile = reader._html_body(mail, rich_mobile=True)
        web = web_reader()(mail.as_bytes())[0]
        for output in (plain, mobile, web):
            self.assertNotIn("onclick", output)
            self.assertNotIn("hidden()", output)
            self.assertNotIn("url(", output)
            self.assertIn("note", output)
        self.assertNotIn("style=", plain)
        self.assertNotIn("<img", plain)
        self.assertIn("cid:logo", mobile)
        self.assertIn("color:#fff", mobile)
        self.assertIn("color:#fff", web)
        self.assertIn("Open secure link", web)
