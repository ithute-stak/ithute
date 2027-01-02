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



class InstalledOperatorCapsuleTests(unittest.TestCase):
    def test_only_sealed_exact_fixture_files_are_staged_and_read(self):
        from offline_operator_capsule import SUPPORT, SELECTED_WORKFLOWS, SECURITY_PROFILES, fixture_paths, stage_capsule, verify_capsule
        with TemporaryDirectory() as temp:
            root = Path(temp) / "repo"
            root.mkdir()
            subprocess.run(["git", "init", "-q", "--object-format=sha1", str(root)], check=True)
            for path in {path for product in SUPPORT for path in fixture_paths(product)}:
                target = root / path
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_text("# " + path + "\n")
            subprocess.run(["git", "-C", str(root), "add", "."], check=True)
            subprocess.run(["git", "-C", str(root), "-c", "user.name=Fixture", "-c",
                            "user.email=fixture@example.invalid", "commit", "-qm", "Fixture"], check=True)
            commit = subprocess.check_output(["git", "-C", str(root), "rev-parse", "HEAD"], text=True).strip()
            destination = Path(temp) / "capsule"
            blobs = stage_capsule(root, destination, "customer_operations", commit)
            self.assertEqual(set(blobs), set(fixture_paths("customer_operations")))
            manifest = sha256((destination / "manifest.json").read_bytes()).hexdigest()
            verify_capsule(destination, "customer_operations", commit, manifest)
            developer = Path(temp) / "developer-capsule"
            dev_blobs = stage_capsule(root, developer, "developer", commit)
            self.assertEqual(set(dev_blobs), set(fixture_paths("developer")))
            self.assertNotIn("scripts/independence/customer_claim_browser.py", dev_blobs)
            self.assertNotIn("scripts/independence/developer_stage_browser.py", blobs)
            self.assertIn("scripts/independence/customer_claim_browser.py", blobs)
            for fixture in ("customer_conversation_restore", "customer_onboarding_restore"):
                path = "scripts/independence/" + fixture + ".py"
                self.assertIn(path, blobs)
                self.assertNotIn(path, dev_blobs)
            for fixture in ("customer_conversation_browser", "customer_onboarding_browser"):
                self.assertNotIn("scripts/independence/" + fixture + ".py", blobs)
            self.assertIn("scripts/independence/developer_stage_browser.py", dev_blobs)
            self.assertIn("scripts/independence/developer_webhook_restore.py", dev_blobs)
            self.assertNotIn("scripts/independence/developer_webhook_restore.py", blobs)
            verify_capsule(developer, "developer", commit,
                           sha256((developer / "manifest.json").read_bytes()).hexdigest())
            # Changing both the file and its declared manifest hash cannot
            # substitute a different capsule after the parent's exact seal.
            original = (destination / "manifest.json").read_bytes()
            (destination / "manifest.json").write_bytes(original + b" ")
            with self.assertRaisesRegex(ValueError, "manifest integrity"):
                verify_capsule(destination, "customer_operations", commit, manifest)
            (destination / "manifest.json").write_bytes(original)
            (destination / "unexpected.py").write_text("# unexpected")
            with self.assertRaisesRegex(ValueError, "Unreviewed source"):
                verify_capsule(destination, "customer_operations", commit, manifest)
            (destination / "unexpected.py").unlink()
            (destination / "scripts/independence/fixture_login.py").write_text("# changed")
            with self.assertRaisesRegex(ValueError, "integrity mismatch"):
                verify_capsule(destination, "customer_operations", commit, manifest)
            fixture = root / "scripts/independence/fixture_login.py"
            original_fixture = fixture.read_bytes()
            fixture.write_text("# changed")
            with self.assertRaisesRegex(ValueError, "differs from exact checkout"):
                stage_capsule(root, Path(temp) / "changed-capsule", "customer_operations", commit)
            fixture.write_bytes(original_fixture)
            for product in ("hosting", "billing", "domains", "hardware", "mail_operations", "operations", "identity", "security", "business_documents", "imail", "office", "accounting"):
                folder = Path(temp) / (product+"-capsule")
                inventory = stage_capsule(root, folder, product, commit)
                self.assertEqual(set(inventory), set(fixture_paths(product)))
                verify_capsule(folder, product, commit, sha256((folder / "manifest.json").read_bytes()).hexdigest())
                for name in SELECTED_WORKFLOWS[product]:
                    self.assertIn("scripts/independence/"+name+".py", inventory)
                self.assertNotIn("scripts/independence/developer_stage_browser.py", inventory)
                self.assertNotIn("scripts/independence/developer_webhook_restore.py", inventory)
                self.assertNotIn("scripts/independence/customer_conversation_restore.py", inventory)
                self.assertNotIn("scripts/independence/customer_onboarding_restore.py", inventory)
            # Each newly reviewed service fixture belongs to one capsule;
            # transitive login/archive support can be reused, but no other
            # product's workflow implementation may enter the seal.
            for owner, names in {
                "billing": ("billing_catalog_acceptance", "billing_catalog_delta"),
                "hosting": ("hosting_project_status_browser", "hosting_project_status_delta"),
                "operations": ("operations_composite_restore", "operations_composite_delta"),
                "mail_operations": ("mail_queue_recovery_browser", "mail_queue_review_delta"),
                "business_documents": ("quotation_browser",),
                "domains": ("domain_address_replacement_browser",),
                "hardware": ("hardware_lifecycle_restore", "hardware_lifecycle_delta", "hardware_maintenance_receipt"),
            }.items():
                for name in names:
                    path = "scripts/independence/" + name + ".py"
                    for product in SUPPORT:
                        self.assertEqual(path in fixture_paths(product), product == owner)
            for product in SUPPORT:
                self.assertEqual("scripts/independence/reviewed_http_sessions.py" in fixture_paths(product),
                                 product in {"mail_operations", "business_documents", "hardware", "domains"})
            for name in ("composite_fixture_login", "composite_login_delta", "workload_archive"):
                self.assertIn("scripts/independence/" + name + ".py", fixture_paths("operations"))
            self.assertEqual(set(fixture_paths("imail")), {
                "scripts/independence/" + name + ".py" for name in (
                    "fixture_runtime", "offline_operator_capsule", "measure_imail",
                    "imail_batch_restore", "imail_complete_inventory", "imail_queue_delta",
                    "workload_archive", "reviewed_workload")})
            self.assertEqual(SECURITY_PROFILES, {"imail": 0, "office": 2, "accounting": 2, "billing": 2, "customer_operations": 2,
                                                "developer": 2, "hosting": 2, "domains": 2,
                                                "hardware": 2, "mail_operations": 2, "operations": 2,
                                                "identity": 2, "security": 2, "business_documents": 2})
            with self.assertRaises(ValueError):
                fixture_paths("not_a_product")

    def test_import_time_fixture_dependencies_are_in_each_product_seal(self):
        # A missing support module must fail before the actual database
        # rehearsal starts. This checks direct import-time fixture edges,
        # not lazy browser-only branches or the full installed runtime.
        import ast
        from offline_operator_capsule import SUPPORT, fixture_paths

        root = Path(__file__).resolve().parent

        def dependencies(name):
            source = ast.parse((root / (name + ".py")).read_bytes())
            for node in source.body:
                if isinstance(node, ast.ImportFrom):
                    if node.level == 1:
                        if node.module:
                            yield node.module.split(".")[0]
                        else:
                            yield from (entry.name for entry in node.names)
                    elif node.module and node.module.startswith("scripts.independence."):
                        yield node.module.split(".")[2]
                    elif node.module == "scripts.independence":
                        yield from (entry.name for entry in node.names)
                elif isinstance(node, ast.Import):
                    yield from (entry.name.split(".")[2] for entry in node.names
                                if entry.name.startswith("scripts.independence."))

        def missing_edges(files):
            return {(fixture, required) for fixture in files
                    for required in dependencies(fixture) if required not in files}

        for product in SUPPORT:
            with self.subTest(product=product):
                files = {Path(path).stem for path in fixture_paths(product)}
                # The product-selecting entrypoint intentionally contains
                # other lazy dispatch branches. Its product-specific seal
                # and dispatch are separately tested.
                files.remove("offline_operator_capsule")
                self.assertEqual(missing_edges(files), set())

        operations = {Path(path).stem for path in fixture_paths("operations")}
        operations.remove("offline_operator_capsule")
        operations.remove("composite_fixture_login")
        self.assertIn(("operations_composite_restore", "composite_fixture_login"),
                      missing_edges(operations))

    def test_selected_operator_workflow_invocation_preserves_each_mode(self):
        from offline_operator_capsule import actual_loopback, native_tls_loopback, run_selected_workflows, SELECTED_WORKFLOWS
        from unittest.mock import Mock, call

        def captures(product):
            fixtures = {name: Mock() for name in SELECTED_WORKFLOWS[product]}
            actual = run_selected_workflows(product, fixtures.__getitem__)
            self.assertEqual(actual, SELECTED_WORKFLOWS[product])
            return [fixtures[name] for name in actual]

        reader, restore = captures("imail")
        self.assertEqual(reader.run.call_args_list, [call(pages=True, mixed=True, client_factory=native_tls_loopback)])
        self.assertEqual(restore.run.call_args_list, [call()])
        office, = captures("office")
        self.assertEqual(office.exercise.call_args_list, [
            call(False, native_workload=True), call(True, native_workload=True)])
        accounting, = captures("accounting")
        self.assertEqual(accounting.run.call_args_list, [
            call(False, browser=False, client_factory=actual_loopback),
            call(True, browser=False, client_factory=actual_loopback)])
        order, certificate, replacement = captures("domains")
        self.assertEqual(order.run.call_args_list, [call(browser=False)])
        self.assertEqual(certificate.run.call_args_list, [
            call(browser=False, secured=False), call(browser=False, secured=True)])
        self.assertEqual(replacement.run.call_args_list, [
            call(False, browser=False), call(True, browser=False)])
        registration, hardware_lifecycle, maintenance_receipt = captures("hardware")
        self.assertEqual(registration.run.call_args_list, [call(browser=False)])
        self.assertEqual(hardware_lifecycle.exercise.call_args_list, [call(False), call(True)])
        self.assertEqual(maintenance_receipt.run.call_args_list, [
            call(False, browser=False), call(True, browser=False)])
        mailbox, queue, mixed_queue = captures("mail_operations")
        self.assertEqual(mailbox.exercise.call_args_list, [
            call(False, browser=False), call(True, browser=False)])
        self.assertEqual(queue.run.call_args_list, [
            call(browser=False, secured=False), call(browser=False, secured=True)])
        self.assertEqual(mixed_queue.exercise.call_args_list, [
            call(secured=secured, reverse=reverse, native_http_login=True)
            for secured in (False, True) for reverse in (False, True)])
        inventory, thresholds, composite_operations = captures("operations")
        self.assertEqual(inventory.exercise.call_args_list, [
            call(secured=False, browser=False, client_factory=actual_loopback),
            call(secured=True, browser=False, client_factory=actual_loopback)])
        self.assertEqual(thresholds.run.call_args_list, [call(browser=False)])
        self.assertEqual(composite_operations.exercise.call_args_list, [call(False), call(True)])
        lifecycle, withdrawal = captures("identity")
        self.assertEqual(lifecycle.exercise.call_args_list, [
            call(False, client_factory=actual_loopback), call(True, client_factory=actual_loopback)])
        self.assertEqual(withdrawal.exercise.call_args_list, [
            call(False, browser=False, client_factory=actual_loopback),
            call(True, browser=False, client_factory=actual_loopback)])
        decision, = captures("security")
        self.assertEqual(decision.run.call_args_list, [call(browser=False, client_factory=actual_loopback)])
        delivery, composite, quotation = captures("business_documents")
        self.assertEqual(delivery.run.call_args_list, [call(browser=False)])
        self.assertEqual(composite.exercise.call_args_list, [call(False), call(True)])
        self.assertEqual(quotation.run.call_args_list, [
            call(browser=False, secured=False), call(browser=False, secured=True)])
        for product in ("customer_operations", "developer", "billing"):
            primary, *rest = captures(product)
            self.assertEqual(primary.run.call_args_list, [
                call(False, client_factory=actual_loopback), call(True, client_factory=actual_loopback)])
            if product == "customer_operations":
                self.assertEqual(rest[0].run.call_args_list,
                                 [call(browser=False, client_factory=actual_loopback)])
                self.assertEqual(len(rest), 3)
                for fixture in rest[1:]:
                    self.assertEqual(fixture.run.call_args_list, [
                        call(False, browser=False, client_factory=actual_loopback),
                        call(True, browser=False, client_factory=actual_loopback)])
            elif product == "developer":
                self.assertEqual(rest[0].run.call_args_list, [call(browser=False)])
                self.assertEqual(rest[1].run.call_args_list, [
                    call(secured=False, browser=False), call(secured=True, browser=False)])
            else:
                self.assertEqual(len(rest), 1)
                self.assertEqual(rest[0].run.call_args_list,
                                 [call(browser=False, client_factory=actual_loopback)])
        reservation, cancellation, status = captures("hosting")
        self.assertEqual(reservation.run.call_args_list, [call(browser=False)])
        self.assertEqual(cancellation.run.call_args_list, [call(browser=False)])
        self.assertEqual(status.exercise.call_args_list, [
            call(secured=False, browser=False, client_factory=actual_loopback),
            call(secured=True, browser=False, client_factory=actual_loopback)])

    def test_office_profiles_have_independent_unchanged_bounded_processes(self):
        from offline_operator_capsule import run_selected_workflows
        from verify_offline_closure import run_operator_capsules
        from unittest.mock import Mock, patch, call

        command = ["fixture-python", "-I", "sealed-capsule", "office", "site", "revision", "digest"]
        for secured, flag in ((False, "--office-security-disabled"), (True, "--office-security-enabled")):
            fixture = Mock()
            self.assertEqual(run_selected_workflows("office", lambda _: fixture, office_security=secured),
                             ("office_composite_restore",))
            fixture.exercise.assert_called_once_with(secured, native_workload=True)
        for product, profile in (("billing",False), ("office","false")):
            with self.assertRaises(ValueError):
                run_selected_workflows(product, Mock(), office_security=profile)
        with patch("verify_offline_closure.subprocess.run") as runner:
            run_operator_capsules(command, product="office", work="work", env={"PATH":"test"})
            self.assertEqual(runner.call_args_list, [
                call(command+[flag], cwd="work",env={"PATH":"test"},check=True,timeout=420)
                for flag in ("--office-security-disabled","--office-security-enabled")])
            runner.reset_mock()
            run_operator_capsules(command, product="billing", work="work", env={})
            runner.assert_called_once_with(command,cwd="work",env={},check=True,timeout=420)
            runner.reset_mock()
            runner.side_effect = subprocess.TimeoutExpired(command,420)
            with self.assertRaises(subprocess.TimeoutExpired):
                run_operator_capsules(command, product="office", work="work", env={})
            runner.assert_called_once()

    def test_identity_representative_profiles_have_separate_bounded_processes(self):
        from offline_operator_capsule import run_representative_workload
        from verify_offline_closure import run_representative_capsules
        from unittest.mock import Mock, patch, call
        command = ["fixture-python", "-I", "sealed", "identity", "site", "revision", "digest"]
        for secured in (False, True):
            fixture = Mock()
            self.assertEqual(run_representative_workload(
                "identity", lambda _: fixture, identity_security=secured), "identity_restore_workload")
            self.assertEqual(fixture.exercise.call_args_list, [call(secured, False), call(secured, True)])
        for product, profile in (("billing", False), ("identity", "false")):
            with self.assertRaises(ValueError):
                run_representative_workload(product, Mock(), identity_security=profile)
        with patch("verify_offline_closure.subprocess.run") as runner:
            run_representative_capsules(command, product="identity", work="work", env={})
            self.assertEqual(runner.call_args_list, [
                call([*command, flag], cwd="work", env={}, check=True, timeout=420)
                for flag in ("--identity-security-disabled", "--identity-security-enabled")])
            runner.reset_mock()
            run_representative_capsules(command, product="billing", work="work", env={})
            runner.assert_called_once_with([*command, "--representative"], cwd="work", env={}, check=True, timeout=420)
            runner.reset_mock()
            runner.side_effect = subprocess.TimeoutExpired(command, 420)
            with self.assertRaises(subprocess.TimeoutExpired):
                run_representative_capsules(command, product="identity", work="work", env={})
            runner.assert_called_once()

    def test_accounting_representative_capsules_keep_both_orders_and_fail_closed(self):
        from offline_operator_capsule import run_representative_workload
        from verify_offline_closure import run_representative_capsules
        from unittest.mock import Mock, patch, call
        command = ["fixture-python", "-I", "sealed", "accounting", "site", "revision", "digest"]
        for secured in (False, True):
            fixture = Mock()
            self.assertEqual(run_representative_workload(
                "accounting", lambda _: fixture, accounting_security=secured), "accounting_native_workload")
            self.assertEqual(fixture.exercise.call_args_list, [
                call(secured=secured, reverse=False), call(secured=secured, reverse=True)])
        for product, profile in (("billing", False), ("accounting", "false")):
            with self.assertRaises(ValueError):
                run_representative_workload(product, Mock(), accounting_security=profile)
        with patch("verify_offline_closure.subprocess.run") as runner:
            run_representative_capsules(command, product="accounting", work="work", env={})
            self.assertEqual(runner.call_args_list, [
                call([*command, flag], cwd="work", env={}, check=True, timeout=420)
                for flag in ("--accounting-security-disabled", "--accounting-security-enabled")])
            runner.reset_mock()
            runner.side_effect = subprocess.TimeoutExpired(command, 420)
            with self.assertRaises(subprocess.TimeoutExpired):
                run_representative_capsules(command, product="accounting", work="work", env={})
            runner.assert_called_once()

    def test_installed_representative_dispatch_and_product_seals(self):
        from offline_operator_capsule import (INSTALLED_REPRESENTATIVE, SUPPORT,
            fixture_paths, run_representative_workload, actual_loopback)
        from unittest.mock import Mock, call

        native = {"billing", "hardware", "hosting", "domains", "customer_operations", "developer"}
        new = {"operations", "identity", "security", "business_documents", "accounting"}
        self.assertEqual(set(INSTALLED_REPRESENTATIVE), native | new)
        for product in native:
            name, entry = INSTALLED_REPRESENTATIVE[product]
            with self.subTest(product=product):
                fixture = Mock()
                sealed = Mock(return_value=fixture)
                self.assertEqual(run_representative_workload(product, sealed), name)
                sealed.assert_called_once_with(name)
                self.assertEqual(getattr(fixture, entry).call_args_list, [
                    call(product, secured=secured, reverse=reverse, native_http_login=True)
                    for secured in (False, True) for reverse in (False, True)])
                files = {Path(path).stem for path in fixture_paths(product)}
                for common in (name, "reviewed_workload", "workload_archive",
                               "composite_fixture_login", "composite_login_delta",
                               "composite_native_sessions"):
                    self.assertIn(common, files)
                for owner, excluded in {
                    "billing": ("hardware_registration_browser", "hardware_reviewed_workload_delta"),
                    "hardware": ("billing_catalog_acceptance", "billing_catalog_delta"),
                    "hosting": ("domains_certificate_browser", "domain_certificate_delta"),
                    "domains": ("hosting_project_status_browser", "hosting_project_status_delta"),
                    "customer_operations": ("developer_stage_browser", "developer_stage_delta"),
                    "developer": ("customer_claim_browser", "customer_claim_delta"),
                }.items():
                    if owner == product:
                        self.assertTrue(set(excluded).isdisjoint(files))
        for product in new:
            with self.subTest(product=product):
                name, entry = INSTALLED_REPRESENTATIVE[product]
                fixture = Mock()
                sealed = Mock(return_value=fixture)
                self.assertEqual(run_representative_workload(product, sealed), name)
                sealed.assert_called_once_with(name)
                if product == "security":
                    expected = [call(reverse, client_factory=actual_loopback) for reverse in (False, True)]
                elif product == "identity":
                    expected = [call(secured, reverse) for secured in (False, True)
                                for reverse in (False, True)]
                else:
                    expected = [call(secured=secured, reverse=reverse) for secured in (False, True)
                                for reverse in (False, True)]
                self.assertEqual(getattr(fixture, entry).call_args_list, expected)
                files = {Path(path).stem for path in fixture_paths(product)}
                support = {"operations": ("operations_composite_restore", "operations_workload_delta",
                                          "composite_fixture_login", "composite_native_sessions"),
                           "identity": ("identity_lifecycle_restore", "identity_batch_delta"),
                           "security": ("security_decision_browser", "security_batch_delta"),
                           "business_documents": ("documents_composite_restore", "documents_composite_delta",
                                "measure_delivery_receipt", "composite_fixture_login", "composite_native_sessions"),
                           "accounting": ("accounting_manual_browser", "accounting_journal_delta",
                                "accounting_workload_oracle", "composite_fixture_login",
                                "composite_login_delta", "composite_native_sessions")}[product]
                self.assertTrue({name, "reviewed_workload", "workload_archive", *support} <= files)
                siblings = new - {product}
                self.assertTrue({INSTALLED_REPRESENTATIVE[x][0] for x in siblings}.isdisjoint(files))
        for product in set(SUPPORT)-set(INSTALLED_REPRESENTATIVE):
            sealed = Mock()
            with self.assertRaises(ValueError):
                run_representative_workload(product, sealed)
            sealed.assert_not_called()

    def test_rollback_read_uses_new_http_connection_without_retry(self):
        # A real synthetic server returns a 500 and deliberately closes the
        # transport. Keep the next receipt read independent and verify the
        # write was never retried.
        from contextlib import contextmanager
        from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
        from threading import Thread
        from types import ModuleType
        from unittest.mock import patch
        from offline_operator_capsule import actual_loopback
        import sys

        calls = []

        class Handler(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def log_message(self, *_):
                pass

            def do_POST(self):
                calls.append(("POST", self.client_address[1]))
                self.send_response(500)
                self.send_header("Content-Length", "0")
                self.end_headers()
                self.close_connection = True

            def do_GET(self):
                calls.append(("GET", self.client_address[1]))
                self.send_response(404)
                self.send_header("Content-Length", "0")
                self.end_headers()

        @contextmanager
        def server(_):
            with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as http:
                worker = Thread(target=http.serve_forever, daemon=True)
                worker.start()
                try:
                    yield "http://127.0.0.1:" + str(http.server_port)
                finally:
                    http.shutdown()
                    worker.join(timeout=5)
                    self.assertFalse(worker.is_alive())

        module = ModuleType("scripts.independence.measure_tenant_sessions")
        module._loopback = server
        with patch.dict(sys.modules, {module.__name__: module}):
            with actual_loopback(object(), raise_server_exceptions=False) as client:
                for _ in range(3):
                    self.assertEqual(client.post("/synthetic-write").status_code, 500)
                    self.assertEqual(client.get("/synthetic-receipt").status_code, 404)
        self.assertEqual([method for method, _ in calls], ["POST", "GET"] * 3)
        self.assertEqual(len({port for _, port in calls}), 6)

    def test_exact_operator_fixture_roots_do_not_contaminate_runtime(self):
        from verify_offline_closure import candidate_roots
        security = "ithute-shared[security]==0.1.0"
        sso = "ithute-shared[sso]==0.1.0"
        pg = "psycopg[binary]==3.3.6"
        crypto = "cryptography==50.0.2"
        for product, extras in {
            "identity": {security, pg, sso},
            "security": {security, pg},
            "business_documents": {security, pg, crypto},
            "customer_operations": {security},
            "developer": {security},
            "billing": {security},
            "hosting": {crypto, security},
            "domains": {security},
            "mail_operations": {security},
            "operations": {security},
            "hardware": {security},
            "office": {security, pg, crypto},
            "imail": {"ithute-imail[postgres]==1.0"},
            "accounting": {security},
        }.items():
            with self.subTest(product=product):
                base, probe = candidate_roots(product, "1.0")
                self.assertEqual(base, ["ithute-"+product.replace("_", "-")+"==1.0"])
                self.assertEqual(set(probe)-set(base), {"httpx==0.28.1"} | extras)
                self.assertEqual(len(probe),len(set(probe)))
        base, prior = candidate_roots("hosting", "1.0", prior=True)
        self.assertEqual(base, ["ithute-hosting==1.0"])
        self.assertEqual(prior, ["ithute-hosting==1.0", "httpx==0.28.1", crypto])
        base, prior = candidate_roots("hardware", "1.0", prior=True)
        self.assertEqual(base, ["ithute-hardware==1.0"])
        self.assertEqual(prior, ["ithute-hardware==1.0", "httpx==0.28.1"])
        for product in ("imail", "office", "accounting"):
            base, prior = candidate_roots(product, "1.0", prior=True)
            self.assertEqual(base, ["ithute-"+product+"==1.0"])
            self.assertEqual(prior, ["ithute-"+product+"==1.0", "httpx==0.28.1"])

    def test_owned_document_engine_is_not_a_sibling_or_general_dependency(self):
        from offline_operator_capsule import allowed_packages, InstalledOnly
        self.assertEqual(allowed_packages("business_documents"), {
            "ithute_business_documents", "ithute_document_engine", "ithute_shared"})
        self.assertEqual(allowed_packages("imail"), {"ithute_imail", "ithute_document_engine"})
        self.assertEqual(allowed_packages("office"), {"ithute_office", "ithute_shared"})
        self.assertEqual(allowed_packages("accounting"), {"ithute_accounting", "ithute_shared"})
        for name in ("identity", "security", "developer"):
            self.assertNotIn("ithute_document_engine", allowed_packages(name))
        with TemporaryDirectory() as temp:
            site = Path(temp)
            engine = site / "ithute_document_engine"
            engine.mkdir()
            (engine / "__init__.py").write_text("# owned fixture module")
            self.assertIsNotNone(InstalledOnly(site, "business_documents").find_spec("ithute_document_engine"))
            self.assertIsNotNone(InstalledOnly(site, "imail").find_spec("ithute_document_engine"))
            with self.assertRaises(ImportError):
                InstalledOnly(site, "imail").find_spec("ithute_shared")
            with self.assertRaises(ImportError):
                InstalledOnly(site, "imail").find_spec("ithute_business_documents")
            with self.assertRaises(ImportError):
                InstalledOnly(site, "identity").find_spec("ithute_document_engine")
            with self.assertRaises(ImportError):
                InstalledOnly(site, "business_documents").find_spec("ithute_office")

    def test_sealed_module_provenance_and_real_numeric_loopback(self):
        from offline_operator_capsule import verify_loaded_modules
        from types import SimpleNamespace
        import sys
        with TemporaryDirectory() as temp:
            root = Path(temp).resolve() / "capsule"
            installed = Path(temp).resolve() / "site"
            mods = {
                "ithute_developer": SimpleNamespace(__file__=str(installed/"ithute_developer/__init__.py")),
                "ithute_shared": SimpleNamespace(__file__=str(installed/"ithute_shared/__init__.py")),
                "scripts": SimpleNamespace(__file__=None, __path__=[str(root/"scripts")]),
                "scripts.independence": SimpleNamespace(__file__=None, __path__=[str(root/"scripts/independence")]),
                "scripts.independence.rehearse": SimpleNamespace(__file__=str(root/"scripts/independence/rehearse.py")),
            }
            verify_loaded_modules(mods, installed, root, "developer")
            for name, wrong in (
                ("ithute_developer", SimpleNamespace(__file__=str(root/"ithute_developer/__init__.py"))),
                ("ithute_billing", SimpleNamespace(__file__=str(installed/"ithute_billing/__init__.py"))),
                ("scripts.independence.rehearse", SimpleNamespace(__file__=str(installed/"scripts/independence/rehearse.py"))),
                ("scripts.independence.extra", SimpleNamespace(__file__=str(root/"scripts/independence/extra.py"))),
                ("scripts.independence", SimpleNamespace(__file__=None, __path__=[str(root/"scripts/independence"), str(installed)])),
            ):
                with self.subTest(name=name), self.assertRaises(RuntimeError):
                    verify_loaded_modules({**mods, name: wrong}, installed, root, "developer")
        module_dir = Path(__file__).resolve().parent
        script = r"""
import sys
from http.client import HTTPConnection
from http.server import BaseHTTPRequestHandler, HTTPServer
from threading import Thread
sys.path.insert(0, sys.argv[1])
from offline_operator_capsule import restrict_network
sys.addaudithook(restrict_network)
class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200)
        self.end_headers()
        self.wfile.write(b"synthetic")
    def log_message(self, *args): pass
# HTTPServer does a reverse lookup of the bound address, so retain the numeric
# loopback guard while allowing exactly that synthetic local lookup.
with HTTPServer(("127.0.0.1",0), Handler) as server:
    work = Thread(target=server.handle_request, daemon=True)
    work.start()
    conn = HTTPConnection("127.0.0.1", server.server_port, timeout=5)
    try:
        conn.request("GET","/fixture")
        response = conn.getresponse()
        assert response.status == 200 and response.read() == b"synthetic"
    finally:
        conn.close()
        work.join(timeout=5)
        assert not work.is_alive()
"""
        subprocess.run([sys.executable, "-I", "-c", script, str(module_dir)],
                       check=True, timeout=15)

    def test_only_local_numeric_address_and_selected_installed_distribution(self):
        from offline_operator_capsule import InstalledOnly, restrict_network
        with TemporaryDirectory() as temp:
            p = Path(temp)
            (p / "ithute_developer").mkdir()
            (p / "ithute_developer/__init__.py").write_text("VALUE = 1")
            (p / "ithute_billing").mkdir()
            (p / "ithute_billing/__init__.py").write_text("VALUE = 2")
            finder = InstalledOnly(p.resolve(), "developer")
            self.assertEqual(Path(finder.find_spec("ithute_developer").origin),
                             p / "ithute_developer/__init__.py")
            with self.assertRaises(ImportError):
                finder.find_spec("ithute_billing")
            with self.assertRaises(ImportError):
                finder.find_spec("ithute_shared")
        restrict_network("socket.connect", (None, ("127.0.0.1", 1)))
        restrict_network("socket.getaddrinfo", ("127.0.0.1", 1))
        for event, args in (("socket.connect", (None, ("192.0.2.1", 1))),
                            ("socket.bind", (None, ("0.0.0.0", 1))),
                            ("socket.getaddrinfo", ("fixture.invalid", 1))):
            with self.subTest(event=event), self.assertRaises(RuntimeError):
                restrict_network(event, args)


class ExplicitConfigurationContract(unittest.TestCase):
    def test_all_catalog_products_require_exact_local_switches(self):
        from importlib.util import module_from_spec, spec_from_file_location
        import sys
        import tomllib
        ROOT = Path(__file__).resolve().parents[2]
        # Directly import the actual pure settings module in the lightweight
        # architecture suite; installed app/PG proof runs in the full capsule.
        name = "_verified_pure_product_settings"
        spec = spec_from_file_location(
            name, ROOT / "shared/backend/src/ithute_shared/settings.py")
        module = module_from_spec(spec)
        sys.modules[name] = module
        try:
            spec.loader.exec_module(module)
            settings = module.ProductSettings
            catalog = tomllib.loads((ROOT / "products/catalog.toml").read_text())
            products = tuple(catalog["products"])
            self.assertEqual(len(products), 14)
            for product in products:
                prefix = f"ITHUTE_{product.upper()}_PRODUCT_"
                other = "billing" if product != "billing" else "office"
                mapping = {prefix + "LEGACY_SESSIONS_FILE": "false",
                           prefix + "SESSION_SECONDS": "120",
                           "ITHUTE_" + other.upper() + "_PRODUCT_LEGACY_SESSIONS_FILE": "bad",
                           "DATABASE_URL": "ignored-synthetic-host"}
                with self.subTest(product=product):
                    self.assertEqual(settings.load(product, mapping),
                                     settings(product, session_seconds=120, legacy_sessions_file=False))
                    self.assertTrue(settings.load(product, {}).legacy_sessions_file)
                    for value in ("0", "False", "disabled", True, ""):
                        with self.assertRaises(ValueError):
                            settings.load(product, {**mapping, prefix + "LEGACY_SESSIONS_FILE": value})
        finally:
            sys.modules.pop(name, None)

if __name__ == "__main__":
    unittest.main()
