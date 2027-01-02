"""Disposable exact-SHA wheel dependency closure, including a fresh venv.

The original first-party package gate remains separate. The CI staging step
downloads only already-installed, exact public wheel versions (no source
builds, credentials, production settings or publishing). From the verified
archive onward pip has no index and a clean environment. The resulting proof
is platform/interpreter-specific, not a signed release or live operation.
"""

from collections import deque
from dataclasses import dataclass
from email.parser import BytesParser
from importlib.metadata import distribution
import json
import os
import re
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import tomllib
import venv
from zipfile import ZipFile

from packaging.requirements import Requirement
from packaging.tags import sys_tags
from packaging.utils import canonicalize_name, parse_wheel_filename
from packaging.version import Version

from verify_backend_wheels import build_wheels
from verify_release_candidate import ROOT, build_candidate, install_candidate, digest_file
from candidate_rollback import Selection, Slot
from offline_operator_capsule import (SUPPORT, SECURITY_PROFILES, SELECTED_WORKFLOWS,
                                      INSTALLED_REPRESENTATIVE, TEST_ONLY_SHARED, stage_capsule)


@dataclass(frozen=True)
class Metadata:
    name: str
    version: str
    requires: tuple[str, ...]
    extras: frozenset[str]


def metadata(name, version, requires=(), extras=()):
    return Metadata(canonicalize_name(name), str(Version(version)),
                    tuple(requires or ()),
                    frozenset(canonicalize_name(x) for x in extras or ()))


def wheel_metadata(path):
    if path.is_symlink() or not path.is_file():
        raise ValueError("Expected a regular wheel")
    name, version, _, tags = parse_wheel_filename(path.name)
    if not tags.intersection(sys_tags()):
        raise ValueError("Wheel is not compatible with this interpreter/platform")
    with ZipFile(path) as archive:
        entries = [n for n in archive.namelist() if n.endswith(".dist-info/METADATA")]
        if len(entries) != 1 or "/" in entries[0].removesuffix("/METADATA"):
            raise ValueError("Expected exactly one top-level wheel metadata entry")
        if archive.getinfo(entries[0]).file_size > 2 * 1024 * 1024:
            raise ValueError("Oversized wheel metadata")
        msg = BytesParser().parsebytes(archive.read(entries[0]))
        if len(msg.get_all("Name", [])) != 1 or len(msg.get_all("Version", [])) != 1:
            raise ValueError("Ambiguous wheel identity")
        node = metadata(msg["Name"], msg["Version"], msg.get_all("Requires-Dist", []),
                        msg.get_all("Provides-Extra", []))
    if name != node.name or version != Version(node.version):
        raise ValueError("Wheel filename/metadata identity mismatch")
    return node


def installed_metadata(name):
    found = distribution(name)
    node = metadata(found.metadata["Name"], found.version, found.requires,
                    found.metadata.get_all("Provides-Extra", []))
    if node.name != name:
        raise ValueError("Installed distribution identity mismatch")
    return node


def dependency_graph(roots, lookup, *, environment=None):
    """Resolve active requirements against an exact, already chosen inventory.

    Every dependency constraint is checked, including a second edge to an
    already-seen package. Extras accumulate and can expose new edges; marker
    contexts always include the base package. Cycles terminate by processing
    each (distribution, extra) at most once.
    """
    pending = deque((Requirement(root), frozenset({""})) for root in roots)
    resolved, processed = {}, {}
    while pending:
        req, parent_extras = pending.popleft()
        if req.marker and not any(req.marker.evaluate(
                {**(environment or {}), "extra": extra}) for extra in parent_extras):
            continue
        if req.url:
            raise ValueError("Unreviewed direct URL dependency")
        name = canonicalize_name(req.name)
        found = resolved.get(name)
        if found is None:
            found = lookup(name)
            if found.name != name:
                raise ValueError("Dependency identity mismatch: " + name)
            resolved[name] = found
        if not req.specifier.contains(found.version, prereleases=True):
            raise ValueError("Dependency version mismatch: " + name)
        extras = frozenset(canonicalize_name(extra) for extra in req.extras)
        if not extras <= found.extras:
            raise ValueError("Unknown requested extra: " + name)
        contexts = extras | {""}
        new_contexts = contexts - processed.get(name, frozenset())
        if new_contexts:
            processed[name] = processed.get(name, frozenset()) | new_contexts
            pending.extend((Requirement(edge), new_contexts) for edge in found.requires)
    return dict(sorted(resolved.items()))


def wheel_inventory(paths):
    result = {}
    for path in paths:
        node = wheel_metadata(path)
        if node.name in result:
            raise ValueError("Multiple wheels for " + node.name)
        result[node.name] = (node, path)
    return result


def compare_closure(roots, planned, wheel_paths):
    """No missing, surplus or substituted wheel; recompute from archive metadata."""
    inventory = wheel_inventory(wheel_paths)
    if set(inventory) != set(planned):
        raise ValueError("Incomplete or surplus wheel inventory")
    for name, (node, _) in inventory.items():
        if Version(node.version) != Version(planned[name].version):
            raise ValueError("Wheel version differs from the runner inventory")
    def lookup(name):
        if name not in inventory:
            raise ValueError("Wheel declares an undeclared dependency: " + name)
        return inventory[name][0]

    actual = dependency_graph(roots, lookup)
    if set(actual) != set(planned):
        raise ValueError("Wheel dependency closure differs from installed inventory")
    # The active graph and optional profiles must also be the same when
    # replayed against the wheel metadata; do not silently accept drift.
    for name, node in actual.items():
        if node != planned[name]:
            raise ValueError("Wheel metadata differs from inspected installed distribution: " + name)
    return inventory


def clean_env(temp):
    # Do not inherit HOME, pip indexes, app configuration or service credentials.
    return {"PATH": os.defpath, "HOME": str(temp), "PIP_CONFIG_FILE": os.devnull,
            "PIP_NO_INPUT": "1", "PIP_DISABLE_PIP_VERSION_CHECK": "1"}


def pip_command(python):
    return [str(python), "-I", "-m", "pip", "--disable-pip-version-check",
            "--no-cache-dir"]


def stage_public_wheels(plan, first_party, destination, temp):
    """CI-only network staging of pre-existing dependency names and versions.

    The actual verification uses no index. No extra repository, package or
    credential is accepted from configuration or the caller. Never download
    a first-party Ithute package from a package index.
    """
    external = {name: node.version for name, node in plan.items() if name not in first_party}
    if any(name.startswith("ithute-") for name in external):
        raise ValueError("Undeclared first-party wheel")
    destination.mkdir()
    if external:
        subprocess.run(
            [*pip_command(sys.executable), "download", "-q", "--no-deps",
             "--only-binary=:all:", "--index-url", "https://pypi.org/simple",
             "--dest", str(destination),
             *(f"{name}=={version}" for name, version in sorted(external.items()))],
            cwd=temp, env=clean_env(temp), check=True, timeout=150,
        )
    return sorted(destination.glob("*.whl"))


def installed_versions(python, work, env):
    data = subprocess.check_output(
        [str(python), "-I", "-c",
         "import json, sys; from importlib.metadata import distributions; "
         "assert sys.prefix != sys.base_prefix; "
         "print(json.dumps([(d.metadata['Name'], d.version) for d in distributions()]))"],
        cwd=work, env=env, text=True, timeout=30,
    )
    pairs = json.loads(data)
    canonical = {canonicalize_name(name): version for name, version in pairs}
    if len(canonical) != len(pairs):
        raise ValueError("Multiple installed distributions")
    return canonical


def install_venv(temp, wheels, expected):
    """Actual fresh environment, no system packages and no package index."""
    space = temp / "clean-runtime"
    if space.exists():
        raise ValueError("Candidate runtime must be new")
    venv.EnvBuilder(with_pip=True, system_site_packages=False, symlinks=False).create(space)
    python = space / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
    work = temp / "empty-work"
    work.mkdir()
    env = clean_env(temp)
    bootstrap = installed_versions(python, work, env)
    if set(bootstrap) & expected.keys():
        raise ValueError("Runtime overlaps bootstrap package; closure is ambiguous")
    subprocess.run(
        [*pip_command(python), "install", "-q", "--no-index", "--only-binary=:all:",
         "--no-compile", "--find-links", str(wheels[0].parent),
         *map(str, wheels)],
        cwd=work, env=env, check=True, timeout=150,
    )
    actual = installed_versions(python, work, env)
    want = {**bootstrap, **{name: node.version for name, node in expected.items()}}
    if actual != want:
        raise ValueError("Offline environment differs from exact dependency inventory")
    subprocess.run([*pip_command(python), "check"], cwd=work, env=env,
                   check=True, timeout=30)
    site = subprocess.check_output(
        [str(python), "-I", "-c", "import sysconfig; print(sysconfig.get_path('purelib'))"],
        cwd=work, env=env, text=True, timeout=30,
    ).strip()
    site = Path(site)
    if not site.resolve().is_relative_to(space.resolve()):
        raise ValueError("Runtime is not isolated")
    return python, site, work, env, bootstrap


def candidate_roots(product, version, *, prior=False):
    """Keep the base runtime closure distinct from existing fixture extras."""
    runtime_roots = ["ithute-" + product.replace("_", "-") + "==" + version]
    # Same explicit test-only HTTP transport already present in standalone CI.
    roots = runtime_roots + ["httpx==0.28.1"]
    if product == "imail" and not prior:
        # Only the current installed operator fixture uses PostgreSQL.
        # Retain the previous version's exact previously tested wheel scope.
        roots.append("ithute-imail[postgres]==" + version)
    if product in TEST_ONLY_SHARED:
        # Existing optional shared authority only in the current acceptance
        # kit, not the base product or the pinned prior wheel graph.
        if not prior:
            roots.append("ithute-shared[security]==0.1.0")
            if product == "office":
                roots.extend(("psycopg[binary]==3.3.6", "cryptography==50.0.2"))
    elif product == "identity" or SECURITY_PROFILES.get(product) == 2:
        # Hosting and Hardware current restored workflows use optional
        # Security; their pinned prior graphs did not use that fixture extra.
        if not (prior and product in {"hosting", "hardware"}):
            roots.append("ithute-shared[security]==0.1.0")
    if product in {"identity", "security", "business_documents"}:
        # Already pinned by these native disposable-store workflow steps.
        roots.append("psycopg[binary]==3.3.6")
    if product == "identity":
        roots.append("ithute-shared[sso]==0.1.0")
    if product in {"hosting", "business_documents"}:
        # Existing pinned synthetic fixture crypto, not a runtime-only root.
        roots.append("cryptography==50.0.2")
    return runtime_roots, roots


# Exact, previously verified extension baseline, not an arbitrary branch/tag.
# This pins the rollback exercise to the repository's known comparison point.
ROLLBACK_REVISION = "d5c7b5fefecc383e3ea16bb944a66670859d5f0d"
ROLLBACK_TREE = "ecc24506ddede6893e60df742a6fc88eb0f06e50"


def assert_prior_checkout(root, product):
    def git(*args):
        return subprocess.check_output(
            ["git", "-C", str(root), *args], text=True, timeout=30
        ).strip()

    if (root.is_symlink() or not (root / ".git").exists()
            or git("rev-parse", "--show-toplevel") != str(root.resolve())
            or git("rev-parse", "HEAD^{commit}") != ROLLBACK_REVISION
            or git("rev-parse", "HEAD^{tree}") != ROLLBACK_TREE):
        raise ValueError("Rollback requires the exact reviewed prior checkout")
    roots = ["shared/backend", "shared/frontend", "products/catalog.toml",
             f"products/{product}/backend", f"products/{product}/frontend",
             "products/business_documents/engine"]
    subprocess.run(["git", "-C", str(root), "diff", "--quiet", "HEAD", "--", *roots],
                   check=True, timeout=30)
    # Build only previously tracked Python package and Dart source. Flutter's
    # untracked build output and generated cache/lock metadata are separate.
    for subpath in ("shared/backend/src", "products/business_documents/engine/src",
                    f"products/{product}/backend/src", "shared/frontend/lib",
                    f"products/{product}/frontend/lib"):
        if not (root / subpath).is_dir():
            continue
        # Do not silently accept ignored code or resource files. Only the
        # pre-existing build helper's ignored cache and .egg-info entries
        # may exist in Python sources; Dart source has no such exception.
        unknown = git("ls-files", "--others", "--", subpath).splitlines()
        if any(not (subpath.endswith("/src") and
                    ("__pycache__" in Path(path).parts or
                     any(part.endswith(".egg-info") for part in Path(path).parts)))
               for path in unknown):
            raise ValueError("Unexpected rollback source file")


def verify_installed_sources(site, sources):
    """Compare prior wheel contents to the exact reviewed build inputs."""
    expected = {}
    for mapping in sources.values():
        for relative, contents in mapping.items():
            if relative in expected:
                raise ValueError("Overlapping prior package source files")
            expected[relative] = contents
    if not expected:
        raise ValueError("Empty previous package")
    actual = {}
    # All first-party roots are explicitly known; third-party packages do
    # not contribute any ithute_ modules. The clean venv inventory is also
    # verified separately by install_venv.
    for folder in site.glob("ithute_*"):
        if folder.name.endswith(".dist-info"):
            continue
        if folder.is_symlink() or not folder.is_dir():
            raise ValueError("Unexpected prior first-party entry")
        for file in folder.rglob("*"):
            if file.is_symlink():
                raise ValueError("Linked installed prior-code entry")
            if file.is_file():
                actual[file.relative_to(site)] = file.read_bytes()
    if expected != actual:
        raise ValueError("Installed prior-code bytes differ from build source")
    return len(actual)


def verify_version_rollback(root, prior_root, temp, product, revision, installed_plan,
                            current_slot, current_runtime):
    """Build, install and rehearse selecting two actual exact-revision kits.

    The prior compiled web tree is built independently from the pinned
    checkout on the same runner. We reuse only the already verified external
    wheel files; no new dependency download, production service or upgrade of
    an existing environment is performed in this acceptance step.
    """
    if revision == ROLLBACK_REVISION:
        raise ValueError("Forward and previous candidate must differ")
    assert_prior_checkout(prior_root, product)
    prior_catalog = tomllib.loads((prior_root / "products/catalog.toml").read_text())["products"]
    if prior_catalog != tomllib.loads((root / "products/catalog.toml").read_text())["products"]:
        raise ValueError("Prior product ownership catalog changed")
    package = prior_root / "products" / product / "backend"
    declared = tomllib.loads((package / "pyproject.toml").read_text())["project"]["dependencies"]
    folders = {}
    for key, relative in (("shared", "shared/backend"),
                          ("document_engine", "products/business_documents/engine")):
        if any(req.startswith("ithute-" + key.replace("_", "-") + "==") for req in declared):
            folders[key] = prior_root / relative
    folders[product] = package
    prior_space = temp / "previous-candidate"
    prior_space.mkdir()
    built, sources, dependencies, versions = build_wheels(prior_space, folders)
    if {product, *dependencies[product]} != set(folders):
        raise ValueError("Incorrect prior first-party closure")
    first_party = wheel_inventory(built.glob("*.whl"))
    runtime_roots, roots = candidate_roots(product, versions[product], prior=True)

    def lookup(name):
        if name in first_party:
            return first_party[name][0]
        if name.startswith("ithute-") or name not in installed_plan:
            raise ValueError("Prior dependency absent from independently verified wheel closure")
        return installed_plan[name][0]

    runtime = dependency_graph(runtime_roots, lookup)
    plan = dependency_graph(roots, lookup)
    if set(first_party) != {name for name in plan if name.startswith("ithute-")}:
        raise ValueError("Undeclared prior first-party dependency")
    artifacts = [first_party[name][1] if name in first_party else installed_plan[name][1]
                 for name in sorted(plan)]
    compare_closure(roots, plan, artifacts)
    prior_web = prior_root / "products" / product / "frontend/build/web"
    bundle = prior_space / "reviewed-prior.zip"
    manifest, digest = build_candidate(prior_web, artifacts, product, ROLLBACK_REVISION, bundle)
    extracted = prior_space / "verified"
    install_candidate(bundle, manifest, digest, extracted)
    verified = sorted((extracted / "wheels").glob("*.whl"))
    resolved = compare_closure(roots, plan, verified)

    runtime_space = prior_space / "base-only"
    runtime_space.mkdir()
    python, site, work, env, _ = install_venv(
        runtime_space, [resolved[name][1] for name in sorted(runtime)], runtime
    )
    previous_runtime = (python, site, work, env)
    files = verify_installed_sources(site, sources)
    if plan != runtime:
        test_space = prior_space / "with-test-extras"
        test_space.mkdir()
        testing, tests_site, tests_work, tests_env, _ = install_venv(test_space, verified, plan)
        assert verify_installed_sources(tests_site, sources) == files
    else:
        testing, tests_site, tests_work, tests_env = previous_runtime

    previous_slot = Slot(product, ROLLBACK_REVISION, manifest, bundle, digest, extracted)
    selection = Selection(prior_space / "local-selection", [previous_slot, current_slot])
    runtimes = {ROLLBACK_REVISION: previous_runtime, revision: current_runtime}

    def probe_selected(expected):
        selected = selection.current()
        assert selected is not None and selected.revision == expected
        interpreter, installed, cwd, own_env = runtimes[selected.revision]
        subprocess.run(
            [str(interpreter), "-I", str(root / "scripts/independence/offline_runtime_probe.py"),
             product, str(installed), str(selected.extracted / "web")],
            cwd=cwd, env=own_env, check=True, timeout=60,
        )
        return selected.validate()

    receipts = []
    receipts.append(selection.activate(ROLLBACK_REVISION, expected=None))
    assert probe_selected(ROLLBACK_REVISION) == receipts[-1]
    prior_test = subprocess.run(
        [str(testing), "-I", str(root / "scripts/independence/verify_backend_wheels.py"),
         "--probe-web-tests", product, str(tests_site), str(extracted / "web"),
         str(package / "tests")],
        cwd=tests_work, env=tests_env, text=True, stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT, timeout=240,
    )
    print(prior_test.stdout, end="", flush=True)
    prior_test.check_returncode()
    matches = re.findall(r"^" + re.escape(product) +
        r" installed candidate regressions: (\d+) cases, (\d+) skipped$",
        prior_test.stdout, re.MULTILINE)
    if len(matches) != 1:
        raise ValueError("Missing or ambiguous prior regression inventory")
    cases, skipped = map(int, matches[0])
    if cases <= skipped or not cases:
        raise ValueError("No previous installed regression actually passed")

    # An actual corrupted archive cannot be staged or alter the earlier kit.
    corrupted = prior_space / "truncated.zip"
    with current_slot.archive.open("rb") as src:
        corrupted.write_bytes(src.read(512))
    rejected = prior_space / "must-not-exist"
    try:
        install_candidate(corrupted, current_slot.manifest, current_slot.digest, rejected)
    except ValueError:
        pass
    else:
        raise AssertionError("Corrupted future candidate was staged")
    assert not rejected.exists() and selection.current() == previous_slot
    # First-party/API and actual compiled assets from the forward candidate,
    # then the old independently installed runtime, then the forward again.
    for target, expected in ((revision, ROLLBACK_REVISION),
                             (ROLLBACK_REVISION, revision),
                             (revision, ROLLBACK_REVISION)):
        receipts.append(selection.activate(target, expected=expected))
        assert probe_selected(target) == receipts[-1]
    try:
        selection.activate(ROLLBACK_REVISION, expected=ROLLBACK_REVISION)
    except ValueError:
        pass
    else:
        raise AssertionError("Stale local selection succeeded")
    assert selection.current() == current_slot
    assert previous_slot.validate() == receipts[0] == receipts[2]
    assert current_slot.validate() == receipts[1] == receipts[3]
    assert_prior_checkout(prior_root, product)
    print(json.dumps({
        "unpublished_rollback_product": product, "prior_revision": ROLLBACK_REVISION,
        "current_revision": revision, "prior_tree": ROLLBACK_TREE,
        "receipts": receipts, "prior_source_files_verified": files,
        "prior_wheels": len(verified), "actual_compiled_asset_and_loopback_probes": 4,
        "prior_installed_regression_cases": cases,
        "prior_installed_regression_skips": skipped,
        "prior_installed_regression_passed": cases - skipped,
        "corrupted_archive_rejected": True,
        "stale_selection_rejected": True, "both_artifact_trees_preserved": True,
        "only_disposable_targets": True, "database_migration": False,
    }, sort_keys=True), flush=True)


def run_operator_capsules(command, *, product, work, env):
    """Keep each actual Office Security profile within the existing bound.

    Both are required. Each runs the full original composite and both mixed
    orders with its own disposable databases, sealed imports and process.
    No retry, skip or timeout change; the parent CI step is unchanged.
    """
    modes = (("--office-security-disabled",), ("--office-security-enabled",)) if product == "office" else ((),)
    for mode in modes:
        subprocess.run([*command, *mode], cwd=work, env=env, check=True, timeout=420)



def run_representative_capsules(command, *, product, work, env):
    # Actual Identity source rehearsal took nearly the full 420s single
    # process budget. Require both profiles in independently bounded sealed
    # processes, each retaining both orders; no retry or extended CI step.
    # The installed Accounting baseline already takes several minutes
    # before the added two-company books/authority workloads. Use the same
    # bounded two-profile structure, keeping both orders in each process.
    modes = (tuple((f"--{product}-security-{profile}",)
                   for profile in ("disabled", "enabled"))
             if product in ("identity", "accounting") else (("--representative",),))
    for mode in modes:
        subprocess.run([*command, *mode], cwd=work, env=env, check=True, timeout=420)


def verify(root, temp, product, revision, *, rollback_source=None):
    catalog = tomllib.loads((root / "products/catalog.toml").read_text())["products"]
    if len(catalog) != 14 or product not in catalog:
        raise ValueError("Unknown catalog product")
    package = root / "products" / product / "backend"
    declared = tomllib.loads((package / "pyproject.toml").read_text())["project"]["dependencies"]
    folders = {}
    for key, relative in (("shared", "shared/backend"),
                          ("document_engine", "products/business_documents/engine")):
        if any(req.startswith("ithute-" + key.replace("_", "-") + "==") for req in declared):
            folders[key] = root / relative
    test_only = {"shared"} if product in TEST_ONLY_SHARED else set()
    if test_only:
        if "shared" in folders:
            raise ValueError("Test-only authority was declared in native product runtime")
        folders["shared"] = root / "shared/backend"
    folders[product] = package
    built, _, dependencies, versions = build_wheels(temp, folders)
    selected = {product, *dependencies[product]}
    if (selected & test_only) or (selected | test_only) != set(folders):
        raise ValueError("Declared first-party dependency mismatch")
    first_party = wheel_inventory(built.glob("*.whl"))
    runtime_roots, roots = candidate_roots(product, versions[product])

    def lookup(name):
        if name in first_party:
            return first_party[name][0]
        if name.startswith("ithute-"):
            raise ValueError("Undeclared first-party dependency")
        return installed_metadata(name)

    runtime = dependency_graph(runtime_roots, lookup)
    plan = dependency_graph(roots, lookup)
    test_only_names = {"ithute-" + name for name in test_only}
    if test_only_names & runtime.keys() or not test_only_names <= plan.keys():
        raise ValueError("Test-only authority contaminated the native runtime graph")
    if set(first_party) != {name for name in plan if name.startswith("ithute-")}:
        raise ValueError("Incorrect first-party dependency closure")
    artifacts = [path for _, path in first_party.values()] + stage_public_wheels(
        plan, first_party, temp / "dependency-wheels", temp)
    compare_closure(roots, plan, artifacts)
    web = root / "products" / product / "frontend/build/web"
    bundle = temp / "complete-candidate.zip"
    manifest, digest = build_candidate(web, artifacts, product, revision, bundle)
    extracted = temp / "verified-complete"
    install_candidate(bundle, manifest, digest, extracted)
    verified = sorted((extracted / "wheels").glob("*.whl"))
    installed_plan = compare_closure(roots, plan, verified)
    # First run the real default app and compiled assets without even the
    # test-only HTTP transport or selected security extra (unless declared
    # by the runtime itself). A test dependency must not mask a missing
    # production import. Both targets are disposable and independent.
    runtime_space = temp / "runtime-only"
    runtime_space.mkdir()
    runtime_wheels = [installed_plan[name][1] for name in sorted(runtime)]
    python, site, work, env, runtime_bootstrap = install_venv(runtime_space, runtime_wheels, runtime)
    subprocess.run(
        [str(python), "-I", str(root / "scripts/independence/offline_runtime_probe.py"),
         product, str(site), str(extracted / "web")],
        cwd=work, env=env, check=True, timeout=60,
    )
    current_runtime = (python, site, work, env)
    if set(runtime) != set(plan):
        full_space = temp / "probe-and-tests"
        full_space.mkdir()
        python, site, work, env, bootstrap = install_venv(full_space, verified, plan)
    else:
        bootstrap = runtime_bootstrap
    # Same installed artifact probe plus full product tests, now without
    # the enclosing runner's third-party site-packages.
    subprocess.run(
        [str(python), "-I", str(root / "scripts/independence/verify_backend_wheels.py"),
         "--probe-web-tests", product, str(site), str(extracted / "web"), str(package / "tests")],
        cwd=work, env=env, check=True, timeout=240,
    )
    # The actual product workflows run again OUTSIDE the checkout, using
    # only this product's verified wheels and selected local Security extra.
    # The original base-only runtime and installed test gate remain intact.
    operator_profiles = 0
    if product in SUPPORT:
        capsule = work / "operator-fixtures"
        fixture_hashes = stage_capsule(root, capsule, product, revision)
        capsule_digest = digest_file(capsule / "manifest.json")
        pg_bin = Path(subprocess.check_output(
            ["pg_config", "--bindir"], cwd=work, env=env, text=True, timeout=10).strip())
        if not pg_bin.is_absolute() or any(not (pg_bin / name).is_file() for name in
            ("initdb", "pg_ctl", "createdb", "pg_dump", "pg_restore")):
            raise RuntimeError("Disposable PostgreSQL tools are unavailable")
        private_env = {**env, "PATH": str(pg_bin) + os.pathsep + os.defpath}
        run_operator_capsules(
            [str(python), "-I", str(capsule / "offline_operator_capsule.py"),
             product, str(site), revision, capsule_digest],
            product=product, work=work, env=private_env,
        )
        operator_profiles = SECURITY_PROFILES[product]
        if product in INSTALLED_REPRESENTATIVE:
            # Same exact verified installation and sealed source root; a
            # separate bounded process preserves the original operator gate
            # and avoids re-installation or sharing a running database.
            run_representative_capsules(
                [str(python), "-I", str(capsule / "offline_operator_capsule.py"),
                 product, str(site), revision, capsule_digest],
                product=product, work=work, env=private_env,
            )
        print(json.dumps({"installed_operator_product": product,
            "checkout": revision, "security_profiles": operator_profiles,
            "fixture_blobs": fixture_hashes, "fixture_manifest_sha256": capsule_digest,
            "actual_loopback_http": True,
            "only_product_and_shared_packages": product not in ("business_documents", "imail"),
            "only_declared_first_party_packages": True,
            "owned_document_engine": product == "business_documents",
            "declared_document_engine": product in ("business_documents", "imail"),
            "native_cookie_profiles": int(product == "imail"),
            "test_only_shared_authority": bool(test_only),
            "base_runtime_excludes_test_only_authority": bool(test_only) and "ithute-shared" not in runtime,
            "selected_operator_workflows": SELECTED_WORKFLOWS[product],
            "installed_representative_workload": INSTALLED_REPRESENTATIVE[product][0]
                if product in INSTALLED_REPRESENTATIVE else None}, sort_keys=True), flush=True)
    if rollback_source is not None:
        verify_version_rollback(root, rollback_source, temp, product, revision,
            installed_plan, Slot(product, revision, manifest, bundle, digest, extracted),
            current_runtime)
    assert digest_file(bundle) == digest
    print(json.dumps({
        "product": product, "checkout": revision, "archive_sha256": digest,
        "python": sys.version.split()[0], "platform": sys.platform,
        "runtime": sorted(runtime), "probe_or_selected_extra_only": sorted(set(plan) - set(runtime)),
        "runtime_bootstrap": runtime_bootstrap, "test_bootstrap": bootstrap,
        "runtime_only_real_http": True, "installed_operator_security_profiles": operator_profiles,
        "installed_native_cookie_profiles": int(product == "imail" and product in SUPPORT),
        "test_only_shared_authority": bool(test_only),
        "base_runtime_excludes_test_only_authority": bool(test_only) and "ithute-shared" not in runtime,
        "wheel_count": len(verified),
        "wheels": {name: {"version": node.version, "file": path.name,
                          "sha256": manifest["files"]["wheels/" + path.name]["sha256"]}
                   for name, (node, path) in installed_plan.items()},
    }, sort_keys=True), flush=True)


def main():
    import argparse
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("product")
    parser.add_argument("--rollback-source", type=Path)
    args = parser.parse_args()
    catalog = tomllib.loads((ROOT / "products/catalog.toml").read_text())["products"]
    if args.product not in catalog:
        raise ValueError("Unknown catalog product")
    revision = subprocess.check_output(
        ["git", "-C", str(ROOT), "rev-parse", "--verify", "HEAD^{commit}"], text=True,
    ).strip()
    product = "products/" + args.product
    subprocess.run(
        ["git", "-C", str(ROOT), "diff", "--quiet", "HEAD", "--",
         product + "/backend/src", product + "/backend/pyproject.toml",
         product + "/frontend/lib", product + "/frontend/web",
         product + "/frontend/pubspec.yaml", product + "/frontend/fonts",
         "shared/backend/src", "shared/backend/pyproject.toml", "shared/frontend/lib",
         "shared/frontend/pubspec.yaml", "products/business_documents/engine/src",
         "products/business_documents/engine/pyproject.toml"],
        check=True,
    )
    with TemporaryDirectory(prefix="ithute-offline-closure-") as space:
        verify(ROOT, Path(space), args.product, revision, rollback_source=args.rollback_source)


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("Assertions required")
    main()
