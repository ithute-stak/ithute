"""Connection-free checks for the explicit, opt-in Office contract."""
import unittest

from ithute_office.configuration import OfficeStorageSettings


class OfficeConfiguration(unittest.TestCase):
    def test_explicit_separate_url_and_no_ambient_fallback(self):
        url = "postgresql+psycopg://fixture:synthetic@127.0.0.1:5432/office_versions"
        values = {"OFFICE_DATABASE_URL": url,
                  "OFFICE_LOGIN_DATABASE_URL": "postgresql://fixture@127.0.0.1/office_login",
                  "ACCOUNTING_DATABASE_URL": "postgresql://fixture@127.0.0.1/accounting",
                  "IMAIL_DATABASE_URL": "postgresql://fixture@127.0.0.1/mail",
                  "DATABASE_URL": "postgresql://fixture@127.0.0.1/platform",
                  "UNRELATED_SETTING": "invalid"}
        settings = OfficeStorageSettings.from_mapping(values)
        self.assertEqual(settings.database_url, url)
        self.assertNotIn("synthetic", repr(settings))
        self.assertEqual(settings, OfficeStorageSettings.from_mapping(dict(values)))
        with self.assertRaises(ValueError):
            OfficeStorageSettings.from_mapping({"DATABASE_URL": url})
        with self.assertRaisesRegex(ValueError, "encryption functions"):
            settings.open(encrypt=None, decrypt=lambda value: value)

    def test_collision_is_refused_before_connection(self):
        url = "postgresql://fixture@127.0.0.1/office_versions"
        for name in ("DATABASE_URL", "IMAIL_DATABASE_URL", "ACCOUNTING_DATABASE_URL",
                     "OFFICE_LOGIN_DATABASE_URL"):
            with self.subTest(setting=name), self.assertRaisesRegex(ValueError, "separate product"):
                OfficeStorageSettings.from_mapping({"OFFICE_DATABASE_URL": url,
                    name: "postgresql+psycopg://other@127.0.0.2:5433/OFFICE%5Fversions"})

    def test_dsns_with_ambiguous_database_or_redirect_options_fail(self):
        base = "postgresql://fixture@127.0.0.1/"
        for url in ("", None, "sqlite:///tmp/test", base, base+"postgres", base+"template1",
                    base+"foo%2Fbar", base+"a"*64, base+"name#ignored",
                    base+"name?dbname=other", base+"name?host=other",
                    base+"name?sslmode=require&sslmode=disable", base+"name?broken",
                    "postgresql://fixture@127.0.0.1:0/name",
                    "postgresql://fixture@127.0.0.1:bad/name"):
            with self.subTest(url=url), self.assertRaisesRegex(ValueError, "explicit dedicated"):
                OfficeStorageSettings.from_mapping({"OFFICE_DATABASE_URL": url})
        for suffix in ("?sslmode=require", "?connect_timeout=5&application_name=office"):
            self.assertEqual(OfficeStorageSettings.from_mapping(
                {"OFFICE_DATABASE_URL": base+"name"+suffix}).database_url, base+"name"+suffix)
