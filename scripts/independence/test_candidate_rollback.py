"""Fast archive/selection regression using clearly synthetic static assets."""
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from hashlib import sha256
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
from threading import Barrier
import unittest
from unittest.mock import patch

import candidate_rollback as rollback
from verify_release_candidate import build_candidate, install_candidate
from test_offline_closure import make_wheel
import verify_offline_closure as closure


class CandidateRollbackTests(unittest.TestCase):
    def setUp(self):
        self.temp = TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.old = self.build("a" * 40, "prior")
        self.new = self.build("b" * 40, "successor")
        self.control = self.root / "selection"
        self.selection = rollback.Selection(self.control, [self.old, self.new])

    def build(self, revision, label, product="hardware"):
        root = self.root / label
        root.mkdir()
        web = root / "web"
        web.mkdir()
        for item in ("index.html", "flutter_bootstrap.js", "main.dart.js"):
            (web / item).write_text(label + " synthetic " + item)
        # A placeholder wheel for archive tests only, never installed.
        wheel = root / "ithute_hardware-0.1.0-py3-none-any.whl"
        wheel.write_bytes(label.encode())
        archive = root / "kit.zip"
        manifest, digest = build_candidate(web, [wheel], product, revision, archive)
        extracted = root / "extracted"
        install_candidate(archive, manifest, digest, extracted)
        return rollback.Slot(product, revision, manifest, archive, digest, extracted)

    def test_exact_forward_rollback_forward_without_overwriting(self):
        self.assertIsNone(self.selection.current())
        for slot, expected in ((self.old, None), (self.new, self.old.revision),
                               (self.old, self.new.revision), (self.new, self.old.revision)):
            self.assertEqual(self.selection.activate(slot.revision, expected=expected),
                             slot.validate())
            self.assertEqual(self.selection.current(), slot)
        self.old.validate()
        self.new.validate()

    def test_bad_archive_or_unreviewed_revision_leaves_old_selected(self):
        self.selection.activate(self.old.revision, expected=None)
        before = (self.control / "selected.json").read_bytes()
        self.new.archive.write_bytes(b"corrupt")
        for revision in (self.new.revision, "f" * 40):
            with self.assertRaises(ValueError):
                self.selection.activate(revision, expected=self.old.revision)
            self.assertEqual((self.control / "selected.json").read_bytes(), before)
            self.assertEqual(self.selection.current(), self.old)

    def test_modified_extracted_slot_rejected(self):
        self.selection.activate(self.old.revision, expected=None)
        (self.new.extracted / "web/index.html").write_text("different")
        with self.assertRaisesRegex(ValueError, "Extracted candidate changed"):
            self.selection.activate(self.new.revision, expected=self.old.revision)
        self.assertEqual(self.selection.current(), self.old)
        self.old.validate()

    def test_extra_and_linked_entries_rejected(self):
        self.selection.activate(self.old.revision, expected=None)
        extra = self.new.extracted / "web/extra.js"
        extra.write_text("synthetic")
        with self.assertRaises(ValueError):
            self.selection.activate(self.new.revision, expected=self.old.revision)
        extra.unlink()
        extra.symlink_to(self.old.extracted / "web/index.html")
        with self.assertRaisesRegex(ValueError, "Linked"):
            self.selection.activate(self.new.revision, expected=self.old.revision)
        self.assertEqual(self.selection.current(), self.old)

    def test_stale_concurrent_switch_has_one_winner(self):
        self.selection.activate(self.old.revision, expected=None)
        gate = Barrier(2)
        def attempt():
            gate.wait(timeout=5)
            try:
                self.selection.activate(self.new.revision, expected=self.old.revision)
                return "committed"
            except ValueError as error:
                self.assertIn("Stale", str(error))
                return "stale"
        with ThreadPoolExecutor(max_workers=2) as pool:
            futures = [pool.submit(attempt) for _ in range(2)]
            self.assertCountEqual([f.result(timeout=10) for f in futures], ["committed", "stale"])
        self.assertEqual(self.selection.current(), self.new)

    def test_rollback_from_failed_selected_artifact(self):
        self.selection.activate(self.old.revision, expected=None)
        self.selection.activate(self.new.revision, expected=self.old.revision)
        failed = self.new.extracted / "web/index.html"
        failed.write_text("damaged after selection")
        with self.assertRaisesRegex(ValueError, "Extracted candidate changed"):
            self.selection.current()
        self.selection.activate(self.old.revision, expected=self.new.revision)
        self.assertEqual(self.selection.current(), self.old)
        self.assertEqual(failed.read_text(), "damaged after selection")
        self.old.validate()
        with self.assertRaises(ValueError):
            self.selection.activate(self.new.revision, expected=self.old.revision)

    def test_mutated_manifest_cannot_redefine_initially_reviewed_slot(self):
        self.selection.activate(self.old.revision, expected=None)
        path = self.new.extracted / "web/index.html"
        path.write_bytes(b"replacement")
        self.new.manifest["files"]["web/index.html"] = {
            "size": len(b"replacement"), "sha256": sha256(b"replacement").hexdigest()}
        # Original kit digest still matches, but the extracted content and
        # mutable caller manifest no longer describe the independently sealed kit.
        with self.assertRaisesRegex(ValueError, "Reviewed candidate identity changed"):
            self.selection.activate(self.new.revision, expected=self.old.revision)
        self.assertEqual(self.selection.current(), self.old)

    def test_mixed_products_or_receipts_rejected(self):
        with self.assertRaises(ValueError):
            rollback.Selection(self.root / "wrong",
                [self.old, replace(self.new, product="billing")])
        self.selection.activate(self.old.revision, expected=None)
        (self.control / "selected.json").write_text('{"revision":"'+self.new.revision+'"}')
        with self.assertRaisesRegex(ValueError, "receipt changed"):
            self.selection.current()
        self.new.validate()
        self.old.validate()


class RealOfflineRollbackTests(unittest.TestCase):
    def test_two_installed_versions_rollback_without_reinstall(self):
        """Real zip/wheel installation and two isolated Python environments.

        The package and web assets are small synthetic fixtures, not a
        substitute for the 14 exact-revision compiled product acceptance jobs.
        """
        with TemporaryDirectory() as temp:
            root = Path(temp)
            slots, runtimes = [], {}
            for revision, version, label in (("a" * 40, "1.0", "prior"),
                                              ("b" * 40, "2.0", "successor")):
                directory = root / label
                directory.mkdir()
                web = directory / "web"
                web.mkdir()
                for name in ("index.html", "flutter_bootstrap.js", "main.dart.js"):
                    (web / name).write_text(label + " synthetic " + name)
                dependency = make_wheel(directory, "fixture-rollback-dep", version,
                                        code=f"VALUE = {label!r}\n")
                package = make_wheel(directory, "ithute-hardware", version,
                                     requires=(f"fixture-rollback-dep=={version}",),
                                     code="from fixture_rollback_dep import VALUE\n")
                inventory = closure.wheel_inventory([package, dependency])
                roots = [f"ithute-hardware=={version}"]
                plan = closure.dependency_graph(roots, lambda name: inventory[name][0])
                archive = directory / "kit.zip"
                manifest, digest = build_candidate(web, [package, dependency],
                                                     "hardware", revision, archive)
                extract = directory / "verified"
                install_candidate(archive, manifest, digest, extract)
                wheels = sorted((extract / "wheels").glob("*.whl"))
                closure.compare_closure(roots, plan, wheels)
                runtime = closure.install_venv(directory, wheels, plan)
                self.assertEqual(closure.verify_installed_sources(runtime[1], {
                    "hardware": {Path("ithute_hardware/__init__.py"):
                                 b"from fixture_rollback_dep import VALUE\n"}}), 1)
                slots.append(rollback.Slot("hardware", revision, manifest,
                                           archive, digest, extract))
                runtimes[revision] = runtime
            selection = rollback.Selection(root / "selected", slots)
            prior, successor = slots
            previous = None
            for target, label, version in ((prior, "prior", "1.0"),
                                            (successor, "successor", "2.0"),
                                            (prior, "prior", "1.0"),
                                            (successor, "successor", "2.0")):
                selection.activate(target.revision, expected=previous)
                selected = selection.current()
                self.assertEqual(selected, target)
                python, site, cwd, env, _ = runtimes[selected.revision]
                result = subprocess.check_output(
                    [str(python), "-I", "-c", "import ithute_hardware,sys; "
                     "from importlib.metadata import version; "
                     "assert sys.prefix != sys.base_prefix; "
                     "print(ithute_hardware.VALUE, version('ithute-hardware'))"],
                    cwd=cwd, env=env, timeout=15, text=True)
                self.assertEqual(result.strip(), f"{label} {version}")
                self.assertEqual((selected.extracted / "web/index.html").read_text(),
                                 label + " synthetic index.html")
                self.assertTrue(site.exists())
                previous = target.revision
            self.assertNotEqual(runtimes[prior.revision][1], runtimes[successor.revision][1])
            for item in slots:
                item.validate()

    def test_source_inventory_rejects_surplus_link_and_modified_bytes(self):
        with TemporaryDirectory() as temp:
            root = Path(temp)
            package = root / "ithute_hardware"
            package.mkdir()
            expected = {"hardware": {Path("ithute_hardware/__init__.py"): b"fixture"}}
            init = package / "__init__.py"
            init.write_bytes(b"fixture")
            self.assertEqual(closure.verify_installed_sources(root, expected), 1)
            extra = package / "extra.py"
            extra.write_bytes(b"unexpected")
            with self.assertRaisesRegex(ValueError, "differ"):
                closure.verify_installed_sources(root, expected)
            extra.unlink()
            extra.symlink_to(init)
            with self.assertRaisesRegex(ValueError, "Linked"):
                closure.verify_installed_sources(root, expected)
            extra.unlink()
            init.write_bytes(b"changed")
            with self.assertRaisesRegex(ValueError, "differ"):
                closure.verify_installed_sources(root, expected)

    def test_exact_source_checkout_rejects_wrong_revision_and_dirty_inputs(self):
        with TemporaryDirectory() as temp:
            root = Path(temp).resolve()
            tracked = root / "products/hardware/backend/src/ithute_hardware/__init__.py"
            tracked.parent.mkdir(parents=True)
            tracked.write_text("fixture\n")
            (root / ".gitignore").write_text("ignored.py\n")
            def git(*args):
                return subprocess.check_output(["git", "-C", str(root), *args],
                                               text=True, timeout=15).strip()
            git("init", "-q", "--object-format=sha1")
            git("add", ".")
            git("-c", "user.name=Fixture", "-c", "user.email=fixture@example.invalid",
                "commit", "-qm", "Synthetic source fixture")
            with self.assertRaisesRegex(ValueError, "exact reviewed prior checkout"):
                closure.assert_prior_checkout(root, "hardware")
            with patch.object(closure, "ROLLBACK_REVISION", git("rev-parse", "HEAD")), \
                    patch.object(closure, "ROLLBACK_TREE", git("rev-parse", "HEAD^{tree}")):
                closure.assert_prior_checkout(root, "hardware")
                tracked.write_text("changed\n")
                with self.assertRaises(subprocess.CalledProcessError):
                    closure.assert_prior_checkout(root, "hardware")
                tracked.write_text("fixture\n")
                ignored = tracked.with_name("ignored.py")
                ignored.write_text("ignored source\n")
                with self.assertRaisesRegex(ValueError, "Unexpected rollback source"):
                    closure.assert_prior_checkout(root, "hardware")
                ignored.unlink()
                closure.assert_prior_checkout(root, "hardware")


if __name__ == "__main__":
    unittest.main()
