"""Small real offline wheels and exact dependency-graph negative cases."""

import base64
import csv
from hashlib import sha256
from io import StringIO
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
import unittest
from zipfile import ZipFile

from verify_offline_closure import (
    compare_closure, dependency_graph, install_venv, metadata, wheel_inventory,
    wheel_metadata,
)
from verify_release_candidate import build_candidate, install_candidate


def make_wheel(directory, name, version, *, requires=(), extras=(), code="VALUE = 42\n", tag="py3-none-any"):
    """Test-only tiny pure-Python wheel; no registry, source build or network."""
    package = name.replace("-", "_")
    dist_info = f"{package}-{version}.dist-info"
    files = {
        f"{package}/__init__.py": code.encode(),
        f"{dist_info}/METADATA": (
            "Metadata-Version: 2.1\n" + f"Name: {name}\nVersion: {version}\n"
            + "".join(f"Requires-Dist: {req}\n" for req in requires)
            + "".join(f"Provides-Extra: {extra}\n" for extra in extras)
            + "\n"
        ).encode(),
        f"{dist_info}/WHEEL": (
            "Wheel-Version: 1.0\nGenerator: ithute-disposable-test\n"
            f"Root-Is-Purelib: true\nTag: {tag}\n"
        ).encode(),
    }
    record = StringIO()
    writer = csv.writer(record, lineterminator="\n")
    for path, data in files.items():
        digest = base64.urlsafe_b64encode(sha256(data).digest()).decode().rstrip("=")
        writer.writerow([path, "sha256=" + digest, len(data)])
    writer.writerow([f"{dist_info}/RECORD", "", ""])
    files[f"{dist_info}/RECORD"] = record.getvalue().encode()
    destination = directory / f"{package}-{version}-{tag}.whl"
    with ZipFile(destination, "w") as archive:
        for path, data in files.items():
            archive.writestr(path, data)
    return destination


class Graph(unittest.TestCase):
    def test_all_edges_extras_markers_and_cycles(self):
        store = {
            "fixture-root": metadata("Fixture_Root", "1",
                                     ["fixture-a>=1", "fixture-a[addon]==1", "absent; sys_platform == 'win32'"]),
            "fixture-a": metadata("fixture-a", "1", ["fixture-b; extra == 'addon'", "fixture-root"], ["addon"]),
            "fixture-b": metadata("fixture-b", "2", ["fixture-a>=1"]),
        }
        graph = dependency_graph(["fixture-root==1"], store.__getitem__, environment={"sys_platform": "linux"})
        self.assertEqual(set(graph), set(store))
        self.assertEqual(set(dependency_graph(["fixture-a"], store.__getitem__,
                                             environment={"sys_platform": "linux"})), set(store))
        with self.assertRaisesRegex(ValueError, "version mismatch"):
            dependency_graph(["fixture-root", "fixture-b<2"], store.__getitem__,
                             environment={"sys_platform": "linux"})

    def test_active_url_unknown_extra_and_unknown_names_fail(self):
        store = {"fixture-root": metadata("fixture-root", "1", ["fixture-a @ https://example.invalid/test.whl"]),
                 "fixture-a": metadata("fixture-a", "1")}
        with self.assertRaisesRegex(ValueError, "direct URL"):
            dependency_graph(["fixture-root"], store.__getitem__)
        with self.assertRaisesRegex(ValueError, "Unknown requested extra"):
            dependency_graph(["fixture-a[unapproved]"], store.__getitem__)
        with self.assertRaises(KeyError):
            dependency_graph(["unavailable"], store.__getitem__)


class Offline(unittest.TestCase):
    def setUp(self):
        space = TemporaryDirectory()
        self.addCleanup(space.cleanup)
        self.root = Path(space.name)
        self.wheels = self.root / "source-wheels"
        self.wheels.mkdir()
        self.paths = [
            make_wheel(self.wheels, "fixture-offline-root", "1.0",
                       requires=("fixture-offline-dep[feature]==2.0",),
                       code="from fixture_offline_dep import VALUE\n"),
            make_wheel(self.wheels, "fixture-offline-dep", "2.0", extras=("feature",),
                       requires=("fixture-offline-leaf==3.0; extra == 'feature'",),
                       code="from fixture_offline_leaf import VALUE\n"),
            make_wheel(self.wheels, "fixture-offline-leaf", "3.0"),
        ]
        self.roots = ["fixture-offline-root==1.0"]
        inv = wheel_inventory(self.paths)
        self.plan = dependency_graph(self.roots, lambda name: inv[name][0])

    def test_real_verified_archive_installs_into_no_system_packages_venv(self):
        web = self.root / "web"
        web.mkdir()
        for name in ("index.html", "flutter_bootstrap.js", "main.dart.js"):
            (web / name).write_text("synthetic fixture " + name)
        archive = self.root / "complete.zip"
        manifest, digest = build_candidate(web, self.paths, "example", "a" * 40, archive)
        extracted = self.root / "verified"
        install_candidate(archive, manifest, digest, extracted)
        wheels = sorted((extracted / "wheels").glob("*.whl"))
        self.assertEqual(set(compare_closure(self.roots, self.plan, wheels)), set(self.plan))
        python, site, work, env, bootstrap = install_venv(self.root, wheels, self.plan)
        self.assertTrue(site.is_relative_to(self.root / "clean-runtime"))
        self.assertNotIn("fixture-offline-root", bootstrap)
        result = subprocess.check_output(
            [str(python), "-I", "-c",
             "import fixture_offline_root, sys; assert sys.prefix != sys.base_prefix; "
             "assert fixture_offline_root.VALUE == 42; print('actual offline import')"],
            cwd=work, env=env, text=True, timeout=15,
        )
        self.assertEqual(result.strip(), "actual offline import")
        with self.assertRaisesRegex(ValueError, "runtime must be new"):
            install_venv(self.root, wheels, self.plan)
        self.assertTrue(site.exists())

    def test_runtime_does_not_install_staged_probe_only_dependency(self):
        make_wheel(self.wheels, "fixture-probe-only", "1.0")
        python, _, work, env, _ = install_venv(self.root, self.paths, self.plan)
        result = subprocess.check_output(
            [str(python), "-I", "-c",
             "from importlib.util import find_spec; import fixture_offline_root; "
             "assert fixture_offline_root.VALUE == 42; "
             "assert find_spec('fixture_probe_only') is None; print('base-only inventory')"],
            cwd=work, env=env, text=True, timeout=15,
        )
        self.assertEqual(result.strip(), "base-only inventory")

    def test_missing_surplus_duplicate_and_replaced_version_are_rejected(self):
        with self.assertRaisesRegex(ValueError, "Incomplete or surplus"):
            compare_closure(self.roots, self.plan, self.paths[:-1])
        other = make_wheel(self.wheels, "surplus", "1.0")
        with self.assertRaisesRegex(ValueError, "Incomplete or surplus"):
            compare_closure(self.roots, self.plan, [*self.paths, other])
        with self.assertRaisesRegex(ValueError, "Multiple wheels"):
            wheel_inventory([*self.paths, self.paths[0]])
        wrong = make_wheel(self.wheels, "fixture-offline-leaf", "4.0")
        with self.assertRaisesRegex(ValueError, "version differs"):
            compare_closure(self.roots, self.plan, [*self.paths[:-1], wrong])

    def test_same_version_changed_metadata_and_wheel_identity_are_rejected(self):
        altered = make_wheel(self.wheels, "fixture-offline-leaf", "3.0",
                             extras=("unexpected",))
        self.assertEqual(altered, self.paths[-1])
        with self.assertRaisesRegex(ValueError, "metadata differs"):
            compare_closure(self.roots, self.plan, self.paths)
        wrong = self.wheels / "different-3.0-py3-none-any.whl"
        wrong.write_bytes(altered.read_bytes())
        with self.assertRaisesRegex(ValueError, "filename/metadata"):
            wheel_metadata(wrong)

    def test_unsupported_tag_and_link_are_rejected(self):
        wrong = make_wheel(self.wheels, "fixture-tag", "1.0", tag="cp27-cp27m-win32")
        with self.assertRaisesRegex(ValueError, "not compatible"):
            wheel_metadata(wrong)
        linked = self.wheels / "fixture-link-1.0-py3-none-any.whl"
        linked.symlink_to(self.paths[0])
        with self.assertRaisesRegex(ValueError, "regular wheel"):
            wheel_metadata(linked)


if __name__ == "__main__":
    unittest.main()
