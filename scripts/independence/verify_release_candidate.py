"""Assemble and install a single disposable, unpublished product candidate.

Only reviewed first-party wheels and the local compiled Flutter web tree are
included. Third-party dependencies must already be in the isolated test runner.
No network, production settings, artifact upload or live deployment.
"""

import argparse
from hashlib import file_digest, sha256
import json
from importlib.metadata import distributions, version
import os
from pathlib import Path, PurePosixPath
import re
import subprocess
import sys
from tempfile import TemporaryDirectory
import tomllib
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

from verify_backend_wheels import build_wheels, check_install

ROOT = Path(__file__).resolve().parents[2]
REQUIRED_WEB = {"web/index.html", "web/flutter_bootstrap.js", "web/main.dart.js"}
MAX_BYTES = 512 * 1024 * 1024
MAX_ENTRIES = 10000


def safe_name(name):
    path = PurePosixPath(name)
    if (
        not name.isprintable()
        or "\\" in name
        or ":" in name
        or path.is_absolute()
        or str(path) != name
        or any(part.startswith(".") for part in path.parts)
        or len(path.parts) < 2
        or path.parts[0] not in {"web", "wheels"}
    ):
        raise ValueError(f"Unexpected candidate path {name[:160]!r}")
    if path.parts[0] == "wheels" and (
        len(path.parts) != 2 or path.suffix != ".whl"
    ):
        raise ValueError("Unexpected wheel path")
    return path


def digest_file(path):
    with path.open("rb") as stream:
        return file_digest(stream, "sha256").hexdigest()


def entries(web, artifacts):
    if web.is_symlink() or not web.is_dir():
        raise ValueError("A compiled web directory is required")
    files = {}
    for path in web.rglob("*"):
        if path.is_symlink():
            raise ValueError("Linked web input")
        relative = path.relative_to(web).as_posix()
        if path.is_dir():
            safe_name("web/" + relative)
            continue
        if not path.is_file():
            raise ValueError("Unexpected web input")
        # Flutter 3.32.8 creates this root-only incremental build-system
        # marker from its MD5 build configuration directory name. It is not
        # a runtime web asset. Never package it, and fail closed if its shape
        # differs. Symlinks, other dot paths and archive entries remain banned.
        if relative == ".last_build_id":
            if path.stat().st_size != 32 or not re.fullmatch(rb"[0-9a-f]{32}", path.read_bytes()):
                raise ValueError("Invalid Flutter build-system marker")
            print("Excluded root Flutter .last_build_id build metadata", flush=True)
            continue
        name = "web/" + relative
        safe_name(name)
        files[name] = path
    for path in artifacts:
        name = "wheels/" + path.name
        safe_name(name)
        if path.is_symlink() or not path.is_file() or name in files:
            raise ValueError("Unexpected wheel input")
        files[name] = path
    if not REQUIRED_WEB <= files.keys() or len(files) > MAX_ENTRIES:
        raise ValueError("Incomplete or oversized frontend")
    if not artifacts or sum(path.stat().st_size for path in files.values()) > MAX_BYTES:
        raise ValueError("Incomplete or oversized candidate")
    if len({name.casefold() for name in files}) != len(files):
        raise ValueError("Colliding candidate paths")
    if any(files[name].stat().st_size == 0 for name in REQUIRED_WEB):
        raise ValueError("Empty primary frontend asset")
    return files


def build_candidate(web, artifacts, product, revision, output):
    if not re.fullmatch(r"[a-z][a-z_]*", product) or not re.fullmatch(
        r"[0-9a-f]{40}", revision
    ):
        raise ValueError("Exact candidate identity required")
    files = entries(web, artifacts)
    manifest = {"product": product, "revision": revision, "files": {}}
    with output.open("xb") as stream, ZipFile(stream, "w") as archive:
        for name, path in sorted(files.items()):
            data = path.read_bytes()
            manifest["files"][name] = {"sha256": sha256(data).hexdigest(), "size": len(data)}
            entry = ZipInfo(name)
            entry.create_system = 3
            entry.external_attr = 0o100644 << 16
            archive.writestr(entry, data, compress_type=ZIP_DEFLATED)
        archive.writestr(
            ZipInfo("manifest.json"),
            json.dumps(manifest, sort_keys=True, separators=(",", ":")).encode(),
        )
    return manifest, digest_file(output)


def install_candidate(archive_path, expected, digest, destination):
    """Check a separately retained manifest and checksum before staging files."""
    if destination.exists() or destination.is_symlink():
        raise ValueError("Candidate installation must be new")
    if digest_file(archive_path) != digest:
        raise ValueError("Candidate archive digest mismatch")
    with ZipFile(archive_path) as archive:
        names = archive.namelist()
        if (
            len(names) > MAX_ENTRIES + 1
            or len(names) != len(set(names))
            or set(names) != {"manifest.json", *expected["files"]}
            or archive.getinfo("manifest.json").file_size > 2 * 1024 * 1024
            or json.loads(archive.read("manifest.json")) != expected
        ):
            raise ValueError("Candidate identity or file inventory mismatch")
        with TemporaryDirectory(prefix="candidate-stage-", dir=destination.parent) as tmp:
            staged = Path(tmp) / "candidate"
            staged.mkdir()
            converted = 0
            for name, metadata in expected["files"].items():
                relative = safe_name(name)
                info = archive.getinfo(name)
                if info.file_size != metadata["size"]:
                    raise ValueError("Candidate file size mismatch")
                converted += info.file_size
                if converted > MAX_BYTES:
                    raise ValueError("Candidate too large")
                data = archive.read(name)
                if sha256(data).hexdigest() != metadata["sha256"]:
                    raise ValueError("Candidate asset digest mismatch")
                target = staged.joinpath(*relative.parts)
                target.parent.mkdir(exist_ok=True, parents=True)
                target.write_bytes(data)
            if destination.exists() or destination.is_symlink():
                raise ValueError("Destination appeared during verification")
            staged.rename(destination)



def verify_runtime_dependencies(installed):
    """Record resolved direct base requirements without resolving any package."""
    from packaging.requirements import Requirement
    from packaging.utils import canonicalize_name

    first_party = {
        canonicalize_name(dist.metadata["Name"]): dist
        for dist in distributions(path=[str(installed)])
    }
    resolved = {}
    for dist in first_party.values():
        for raw in dist.requires or ():
            requirement = Requirement(raw)
            if requirement.marker and not requirement.marker.evaluate({"extra": ""}):
                continue
            name = canonicalize_name(requirement.name)
            if requirement.url:
                raise ValueError("Unreviewed direct URL dependency")
            if name.startswith("ithute-"):
                if name not in first_party:
                    raise ValueError("Missing declared first-party dependency")
                actual = first_party[name].version
            else:
                actual = version(name)
            if not requirement.specifier.contains(actual, prereleases=True):
                raise ValueError("Installed direct dependency version mismatch: " + name)
            resolved[name] = actual
    return dict(sorted(resolved.items()))

def verify(root, temp, product, revision, web):
    catalog = tomllib.loads((root / "products/catalog.toml").read_text())["products"]
    if len(catalog) != 14 or product not in catalog:
        raise ValueError("Unknown catalog product")
    package = root / "products" / product / "backend"
    requirements = tomllib.loads((package / "pyproject.toml").read_text())["project"]["dependencies"]
    folders = {}
    for key, relative in (
        ("shared", "shared/backend"),
        ("document_engine", "products/business_documents/engine"),
    ):
        if any(req.startswith("ithute-" + key.replace("_", "-") + "==") for req in requirements):
            folders[key] = root / relative
    folders[product] = package
    wheels, sources, dependencies, versions = build_wheels(temp, folders)
    selected = [product, *dependencies[product]]
    if set(selected) != set(folders):
        raise ValueError("Declared candidate dependency mismatch")
    artifacts = []
    for name in selected:
        (wheel,) = wheels.glob("ithute_" + name + "-*.whl")
        artifacts.append(wheel)
    bundle = temp / "candidate.zip"
    manifest, digest = build_candidate(web, artifacts, product, revision, bundle)
    extracted = temp / "verified"
    install_candidate(bundle, manifest, digest, extracted)

    # Reinstall from the verified archive rather than the build workspace.
    # Start with a clean candidate directory and the runner's third-party deps.
    installed = temp / "installed"
    work = temp / "empty"
    work.mkdir()
    env = {"PATH": os.defpath, "HOME": str(temp), "PIP_CONFIG_FILE": os.devnull}
    subprocess.run(
        [
            sys.executable, "-I", "-m", "pip", "--disable-pip-version-check",
            "--no-cache-dir", "install", "-q", "--no-index", "--no-deps",
            "--no-compile", "--target", installed,
            *sorted((extracted / "wheels").glob("*.whl")),
        ],
        cwd=work, env=env, check=True, timeout=60,
    )
    count = check_install(installed, selected, sources, versions)
    resolved = verify_runtime_dependencies(installed)
    # The actual built artifact (not just the small unit-test ZIP) must
    # refuse a mismatched identity without touching the verified candidate.
    rejected = temp / "rejected"
    try:
        install_candidate(bundle, dict(manifest, revision="0" * 40), digest, rejected)
    except ValueError:
        pass
    else:
        raise AssertionError("Foreign candidate revision accepted")
    assert not rejected.exists()
    assert digest_file(bundle) == digest
    assert all(digest_file(extracted / name) == metadata["sha256"]
               for name, metadata in manifest["files"].items())
    subprocess.run(
        [sys.executable, "-I", root / "scripts/independence/verify_backend_wheels.py",
         "--probe-web-tests", product, installed, extracted / "web", package / "tests"],
        cwd=work, env=env, check=True, timeout=240,
    )
    print(product, "verified candidate archive SHA-256", digest,
          "direct runtime dependencies", json.dumps(resolved, sort_keys=True), flush=True)
    print(product, revision, len(selected), "installed wheels,", count,
          "verified package files,", len(manifest["files"]) - len(selected),
          "verified web assets (three served); disposable candidate", flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("product")
    args = parser.parse_args()
    # The path and revision are fixed to this reviewed checkout.
    revision = subprocess.check_output(
        ["git", "-C", str(ROOT), "rev-parse", "--verify", "HEAD^{commit}"],
        text=True,
    ).strip()
    catalog = tomllib.loads((ROOT / "products/catalog.toml").read_text())["products"]
    if args.product not in catalog:
        raise ValueError("Unknown catalog product")
    product = "products/" + args.product
    # The CI step builds the frontend immediately before this rehearsal.
    # Refuse tracked source modifications rather than label dirty input as HEAD.
    subprocess.run(
        ["git", "-C", str(ROOT), "diff", "--quiet", "HEAD", "--",
         product + "/backend/src", product + "/backend/pyproject.toml",
         product + "/frontend/lib", product + "/frontend/web",
         product + "/frontend/pubspec.yaml", product + "/frontend/fonts",
         "shared/backend/src", "shared/backend/pyproject.toml",
         "shared/frontend/lib", "shared/frontend/pubspec.yaml",
         "products/business_documents/engine/src",
         "products/business_documents/engine/pyproject.toml"],
        check=True,
    )
    web = ROOT / product / "frontend/build/web"
    with TemporaryDirectory(prefix="ithute-unpublished-candidate-") as space:
        verify(ROOT, Path(space), args.product, revision, web)


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("Assertions required")
    main()
