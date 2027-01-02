"""Candidate integrity and installation tests, entirely synthetic."""

from hashlib import sha256
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from zipfile import ZipFile

from browser_controls import verify_compiled_fonts
from verify_release_candidate import build_candidate, digest_file, install_candidate


class Candidate(unittest.TestCase):
    def setUp(self):
        space = TemporaryDirectory()
        self.addCleanup(space.cleanup)
        self.root = Path(space.name)
        self.web = self.root / "web"
        self.web.mkdir()
        for name in ("index.html", "flutter_bootstrap.js", "main.dart.js"):
            (self.web / name).write_text(name)
        self.wheel = self.root / "ithute_example-0.1-py3-none-any.whl"
        self.wheel.write_bytes(b"synthetic wheel bytes")
        self.bundle = self.root / "candidate.zip"
        self.manifest, self.digest = self.build(self.bundle)

    def build(self, path):
        return build_candidate(self.web, [self.wheel], "example", "a" * 40, path)

    def install(self, *, path=None, manifest=None, digest=None, name="installed"):
        dest = self.root / name
        install_candidate(path or self.bundle, manifest or self.manifest,
                          digest or self.digest, dest)
        return dest

    def test_repeatable_archive_and_two_independent_installations(self):
        another = self.root / "repeat.zip"
        other_manifest, other_digest = self.build(another)
        self.assertEqual((other_manifest, other_digest), (self.manifest, self.digest))
        first = self.install()
        second = self.install(path=another, name="second")
        for name, metadata in self.manifest["files"].items():
            self.assertEqual(sha256((first / name).read_bytes()).hexdigest(), metadata["sha256"])
            self.assertEqual((first / name).read_bytes(), (second / name).read_bytes())
        with self.assertRaises(ValueError):
            self.install()
        self.assertEqual((first / "web/index.html").read_text(), "index.html")

    def test_wrong_revision_product_and_changed_bytes_preserve_first(self):
        first = self.install()
        for wrong in (dict(self.manifest, product="another"), dict(self.manifest, revision="b" * 40)):
            with self.assertRaises(ValueError):
                self.install(manifest=wrong, name="rejected")
            self.assertFalse((self.root / "rejected").exists())
        broken = self.root / "broken.zip"
        with ZipFile(self.bundle) as good, ZipFile(broken, "w") as bad:
            for name in good.namelist():
                data = good.read(name)
                if name == "web/main.dart.js":
                    data = b"X" + data[1:]
                bad.writestr(name, data)
        with self.assertRaisesRegex(ValueError, "archive digest"):
            self.install(path=broken, name="rejected")
        # Even a fresh archive checksum is insufficient when a separately
        # retained expected file manifest disagrees.
        with self.assertRaisesRegex(ValueError, "asset digest"):
            self.install(path=broken, digest=digest_file(broken), name="rejected")
        self.assertFalse((self.root / "rejected").exists())
        self.assertEqual((first / "web/main.dart.js").read_text(), "main.dart.js")

    def test_unexpected_or_missing_entries_are_rejected(self):
        for mode in ("extra", "missing", "manifest"):
            bad_path = self.root / (mode + ".zip")
            with ZipFile(self.bundle) as good, ZipFile(bad_path, "w") as bad:
                for name in good.namelist():
                    if mode == "missing" and name == "web/main.dart.js":
                        continue
                    data = good.read(name)
                    if mode == "manifest" and name == "manifest.json":
                        data = json.dumps(dict(self.manifest, product="another")).encode()
                    bad.writestr(name, data)
                if mode == "extra":
                    bad.writestr("web/../unreviewed.txt", b"fixture")
            with self.assertRaises(ValueError):
                self.install(path=bad_path, digest=digest_file(bad_path), name="rejected")
            self.assertFalse((self.root / "rejected").exists())

    def test_flutter_incremental_marker_is_not_a_runtime_asset(self):
        marker = self.web / ".last_build_id"
        marker.write_bytes(b"a" * 32)
        manifest, digest = self.build(self.root / "with-marker.zip")
        self.assertEqual((manifest, digest), (self.manifest, self.digest))
        self.assertNotIn("web/.last_build_id", manifest["files"])
        marker.write_bytes(b"not a build id")
        with self.assertRaisesRegex(ValueError, "Invalid Flutter build-system marker"):
            self.build(self.root / "malformed-marker.zip")
        marker.unlink()
        marker.symlink_to(self.web / "index.html")
        with self.assertRaisesRegex(ValueError, "Linked web input"):
            self.build(self.root / "linked-marker.zip")
        marker.unlink()
        marker.mkdir()
        with self.assertRaisesRegex(ValueError, "Unexpected candidate path"):
            self.build(self.root / "directory-marker.zip")

    def test_other_hidden_input_and_hidden_archive_entries_remain_forbidden(self):
        hidden = self.web / ".unexpected"
        hidden.write_text("fixture")
        with self.assertRaisesRegex(ValueError, "Unexpected candidate path"):
            self.build(self.root / "hidden.zip")
        hidden.unlink()
        folder = self.web / "assets"
        folder.mkdir()
        (folder / ".last_build_id").write_bytes(b"b" * 32)
        with self.assertRaisesRegex(ValueError, "Unexpected candidate path"):
            self.build(self.root / "nested-marker.zip")
        bad_path = self.root / "hidden-entry.zip"
        with ZipFile(self.bundle) as good, ZipFile(bad_path, "w") as bad:
            for name in good.namelist():
                bad.writestr(name, good.read(name))
            bad.writestr("web/.last_build_id", b"b" * 32)
        with self.assertRaises(ValueError):
            self.install(path=bad_path, digest=digest_file(bad_path), name="rejected")
        self.assertFalse((self.root / "rejected").exists())

    def test_incomplete_or_linked_build_is_rejected(self):
        (self.web / "main.dart.js").unlink()
        with self.assertRaises(ValueError):
            self.build(self.root / "incomplete.zip")
        (self.web / "main.dart.js").symlink_to(self.web / "index.html")
        with self.assertRaises(ValueError):
            self.build(self.root / "linked.zip")


class LocalFontContract(unittest.TestCase):
    def test_compiled_manifest_and_font_bytes_must_match_reviewed_source(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            source = root / "fonts"
            build = root / "build/web"
            compiled = build / "assets/fonts"
            source.mkdir()
            compiled.mkdir(parents=True)
            faces = []
            for name in ("Regular", "Medium", "Bold", "Italic"):
                filename = f"Roboto-{name}.ttf"
                contents = f"synthetic font fixture {name}".encode()
                (source / filename).write_bytes(contents)
                (compiled / filename).write_bytes(contents)
                faces.append({"asset": f"fonts/{filename}"})
            for directory in (source, compiled):
                (directory / "Roboto_LICENSE.txt").write_text("fixture license")
            manifest = build / "assets/FontManifest.json"
            manifest.write_text(json.dumps([{"family": "Roboto", "fonts": faces}]))
            verify_compiled_fonts(build)
            (compiled / "Roboto-Regular.ttf").write_bytes(b"changed")
            with self.assertRaises(AssertionError):
                verify_compiled_fonts(build)
            (compiled / "Roboto-Regular.ttf").write_bytes(
                (source / "Roboto-Regular.ttf").read_bytes()
            )
            manifest.write_text(json.dumps([{"family": "Roboto", "fonts": faces[:-1]}]))
            with self.assertRaisesRegex(AssertionError, "Missing compiled Roboto face"):
                verify_compiled_fonts(build)
