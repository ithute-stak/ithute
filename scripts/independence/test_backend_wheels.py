"""Pure filesystem regression checks for the offline installation comparison."""

from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from verify_backend_wheels import check_install


class InstalledKit(unittest.TestCase):
    def setUp(self):
        space = TemporaryDirectory()
        self.addCleanup(space.cleanup)
        self.root = Path(space.name)
        self.migration = Path("ithute_example/migrations/001.sql")
        self.sql = self.root / self.migration
        self.sql.parent.mkdir(parents=True)
        self.sql.write_bytes(b"SELECT 1")
        self.metadata = self.root / "ithute_example-1.0.dist-info/METADATA"
        self.metadata.parent.mkdir()
        self.metadata.write_text("Name: ithute-example\nVersion: 1.0\n")
        self.compare()

    def compare(self):
        check_install(
            self.root,
            ["example"],
            {"example": {self.migration: b"SELECT 1"}},
            {"example": "1.0"},
        )

    def test_missing_or_changed_migration(self):
        self.sql.write_bytes(b"SELECT 2")
        with self.assertRaises(ValueError):
            self.compare()
        self.sql.unlink()
        with self.assertRaises(ValueError):
            self.compare()

    def test_unexpected_sibling_and_wrong_distribution(self):
        sibling = self.root / "ithute_another.py"
        sibling.write_text("pass")
        with self.assertRaises(ValueError):
            self.compare()
        sibling.unlink()
        self.metadata.write_text("Name: ithute-example\nVersion: 1.1\n")
        with self.assertRaises(ValueError):
            self.compare()
