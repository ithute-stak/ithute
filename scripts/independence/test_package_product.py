import hashlib
from io import BytesIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
import zipfile

from package_product import build, git


class Packaging(unittest.TestCase):
    def setUp(self):
        fixture = TemporaryDirectory()
        self.addCleanup(fixture.cleanup)
        self.root = Path(fixture.name)
        git(self.root, "init", "--quiet")
        for path in (
            "shared/backend/pyproject.toml",
            "shared/frontend/pubspec.yaml",
            "products/one/frontend/pubspec.yaml",
            "products/one/frontend/lib/main.dart",
            "products/two/backend/src/app.py",
            "host/settings.py",
            "products/business_documents/engine/pyproject.toml",
        ):
            self.add(path, "fixture")
        self.add("products/catalog.toml", '[products]\none="One"\ntwo="Two"')
        self.add("products/one/backend/pyproject.toml", "[project]\ndependencies=[]")

    def add(self, path, content):
        file = self.root / path
        file.parent.mkdir(exist_ok=True, parents=True)
        file.write_text(content)
        git(self.root, "add", "--", path)

    def pack(self, product="one"):
        output = BytesIO()
        tree = git(self.root, "write-tree").decode().strip()
        build(self.root, tree, product, output)
        return output.getvalue()

    def test_isolated_and_repeatable(self):
        self.add("products/one/frontend/integrated/nginx.conf", "host only")
        self.add("products/one/contracts/api.json", "{}")
        kit = self.pack()
        (self.root / "products/one/frontend/lib/main.dart").write_text("unstaged")
        self.assertEqual(kit, self.pack())
        with zipfile.ZipFile(BytesIO(kit)) as archive:
            self.assertIn("products/one/contracts/api.json", archive.namelist())
            self.assertNotIn(
                "products/one/frontend/integrated/nginx.conf", archive.namelist()
            )
            manifest = json.loads(archive.read("manifest.json"))
            for path, digest in manifest["sha256"].items():
                self.assertTrue(path.startswith(("shared/", "products/one/")))
                self.assertEqual(hashlib.sha256(archive.read(path)).hexdigest(), digest)
            self.assertEqual(len(archive.namelist()), len(manifest["sha256"]) + 1)

    def test_optional_engine(self):
        self.add(
            "products/one/backend/pyproject.toml",
            '[project]\ndependencies=["ithute-document-engine==0.1.0"]',
        )
        with zipfile.ZipFile(BytesIO(self.pack())) as archive:
            self.assertIn(
                "products/business_documents/engine/pyproject.toml", archive.namelist()
            )

    def test_reject(self):
        with self.assertRaises(ValueError):
            self.pack("../one")
        link = self.root / "products/one/frontend/link.dart"
        link.symlink_to("lib/main.dart")
        git(self.root, "add", "--", "products/one/frontend/link.dart")
        with self.assertRaises(ValueError):
            self.pack()
