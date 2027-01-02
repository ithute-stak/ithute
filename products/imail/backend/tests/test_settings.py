import json
import unittest
from unittest.mock import Mock

import redis
from fastapi import HTTPException, Response

from ithute_imail.settings import preferences, storage


class SettingsTests(unittest.TestCase):
    def test_initial_import_and_stale_tab(self):
        db = Mock()
        db.get.return_value = "dark"
        change = preferences.ThemeChange(
            address=" USER@example.test ", theme="system", initialize=True
        )
        response = Response()
        result = preferences.appearance(
            lambda: db, response, "user@example.test", "hosted", change
        )
        self.assertEqual(result["theme"], "dark")
        db.set.assert_called_once_with(
            "webmail:appearance:v1:hosted:user@example.test", "system", nx=True
        )
        self.assertEqual(response.headers["Cache-Control"], "private, no-store")
        with self.assertRaises(HTTPException) as error:
            preferences.appearance(
                lambda: db, response, "other@example.test", "hosted", change
            )
        self.assertEqual(error.exception.status_code, 409)
        db.set.assert_called_once()

    def test_sidebar_preserves_unset_and_expanded_states(self):
        db = Mock()
        db.get.side_effect = [None, "0", "1"]
        for expected in (None, False, True):
            result = preferences.sidebar(
                lambda: db, Response(), "A@example.test", "external"
            )
            self.assertIs(result["collapsed"], expected)
            db.get.assert_called_with("webmail:sidebar:v1:external:a@example.test")

    def test_sidebar_store_failure(self):
        db = Mock()
        db.get.side_effect = redis.RedisError()
        with self.assertRaises(HTTPException) as error:
            preferences.sidebar(lambda: db, Response(), "a@example.test", "hosted")
        self.assertEqual(error.exception.status_code, 503)

    def test_external_profile_retains_session_lifetime_and_fields(self):
        db = Mock()
        db.ttl.return_value = 42
        db.get.side_effect = ['{"folder":"Sent"}', '{"port":993}']
        storage.update_external_display_name(
            "token",
            "a@example.test",
            "Name",
            redis_client=lambda: db,
            session_key_for=lambda token: "session",
            profile_key_for=lambda address: "profile",
        )
        key, ttl, value = db.setex.call_args.args
        self.assertEqual((key, ttl), ("session", 42))
        self.assertEqual(json.loads(value), {"folder": "Sent", "display_name": "Name"})
        self.assertEqual(db.set.call_args.args[0], "profile")
        self.assertEqual(
            json.loads(db.set.call_args.args[1]), {"port": 993, "display_name": "Name"}
        )

    def test_display_name_and_signature_compatibility(self):
        db = Mock()
        names = storage.DisplayNames(lambda: db)
        names.save_display_name("User@example.test", " A\r\n B ")
        db.set.assert_called_once_with("webmail:display-name:user@example.test", "A B")
        names.save_display_name("User@example.test", " ")
        db.delete.assert_called_once_with("webmail:display-name:user@example.test")
        signatures = storage.SignatureStore(lambda: db)
        saved = signatures.save_signature(
            "User@example.test", '<strong onclick="bad()">Name</strong>'
        )
        self.assertNotIn("onclick", saved["html"])
        self.assertIn("Name", saved["html"])
        db.set.assert_called_with("webmail:signature:user@example.test", saved["html"])
