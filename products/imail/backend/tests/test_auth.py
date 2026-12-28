"""Exercise the product without a host application, database or mail server."""

import unittest
from types import SimpleNamespace
from unittest.mock import Mock

import redis
from fastapi import HTTPException

from ithute_imail.auth import accounts, external, hosted, limits, state


class Sessions(unittest.TestCase):
    def setUp(self):
        self.store = Mock()
        self.options = dict(
            redis=lambda: self.store,
            imap=Mock(),
            encrypt_secret=Mock(return_value="sealed"),
            decrypt_secret=Mock(return_value="test-only"),
            hash_token=Mock(return_value="digest"),
            settings=SimpleNamespace(webmail_session_ttl_seconds=600),
        )
        self.hosted = hosted.HostedSessions(
            **self.options, close_imap=Mock(), call_authenticate=Mock()
        )

    def test_hosted_expiration_and_revocation(self):
        for remember, ttl in [(False, 600), (True, 30 * 86400)]:
            token = self.hosted.create_session(
                "A@Example.test", "test-only", remember_me=remember
            )
            key, duration, raw = self.store.setex.call_args.args
            self.assertEqual((key, duration), ("webmail:session:digest", ttl))
            self.assertNotIn("test-only", raw)
            self.assertNotIn(token, raw)
            self.store.get.return_value = raw
            self.assertEqual(
                self.hosted.session_credentials(token), ("a@example.test", "test-only")
            )
            self.hosted.delete_session(token)
            self.store.delete.assert_called_with(key)
            self.store.get.return_value = None
            with self.assertRaisesRegex(hosted.WebmailError, "expired"):
                self.hosted.session_credentials(token)

    def test_hosted_auth_failure_writes_nothing(self):
        self.hosted.call_authenticate.side_effect = hosted.WebmailError("failed")
        with self.assertRaises(hosted.WebmailError):
            self.hosted.create_session("a@example.test", "test-only")
        self.store.setex.assert_not_called()

    def test_external_profile_is_separate_and_private(self):
        sessions = external.ExternalSessions(
            **self.options,
            smtp=Mock(),
            call_test_account=Mock(),
            call_assert_public_host=Mock(),
        )
        config = external.ExternalMailboxConfig(
            "a@example.test",
            "a",
            "test-only",
            "Example",
            "imap.example.test",
            993,
            "ssl",
            "smtp.example.test",
            587,
            "starttls",
        )
        token = sessions.create_session(config)
        key, ttl, raw = self.store.setex.call_args.args
        self.assertEqual((key, ttl), ("webmail:external-session:digest", 600))
        self.assertNotIn("test-only", raw)
        self.store.get.return_value = raw
        restored = sessions.session_config(token)
        self.assertEqual(restored, config)
        self.assertNotIn("password", restored.public_dict())

    def test_no_implicit_primary_on_bad_selector(self):
        handler = accounts.HostedAccounts(
            **{name: Mock() for name in accounts.HostedAccounts.__annotations__}
        )
        for headers, code in [
            ({"x-imail-account-id": "missing"}, 403),
            ({"x-imail-account-request": "1"}, 401),
        ]:
            with self.assertRaises(HTTPException) as error:
                handler._scoped_credentials(
                    SimpleNamespace(headers=headers, cookies={}), "primary"
                )
            self.assertEqual(error.exception.status_code, code)
        handler.session_credentials.assert_not_called()

    def test_login_store_failure_stops_authentication(self):
        guard = limits.LoginLimits(
            redis=lambda: self.store, settings=self.options["settings"]
        )
        self.store.ttl.side_effect = redis.RedisError()
        with self.assertRaises(limits.SecurityControlUnavailable):
            guard.webmail_login_allowed("a@example.test", "127.0.0.1")

    def test_oauth_state_is_consumed_once(self):
        oauth = state.OAuthState(
            redis=lambda: self.store,
            hash_token=lambda _: "digest",
            provider_config=Mock(),
        )
        pipe = self.store.pipeline.return_value
        pipe.execute.side_effect = [
            ('{"mailbox_id":"mail","provider":"google"}', 1),
            (None, 0),
        ]
        self.assertEqual(oauth.consume_state("nonce")["mailbox_id"], "mail")
        pipe.delete.assert_called_with("webmail:oauth-state:digest")
        with self.assertRaises(state.MailOAuthError):
            oauth.consume_state("nonce")
