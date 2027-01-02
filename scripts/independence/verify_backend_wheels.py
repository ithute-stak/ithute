"""Offline wheel build, isolated install and factory checks. No deployment."""

from importlib import import_module
from importlib.machinery import PathFinder
from importlib.metadata import distributions
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
import tomllib


def probe(product, installed, web=None, tests=None):
    """Run under -I from an empty directory, using only this kit for Ithute imports."""

    class KitOnly:
        @staticmethod
        def find_spec(fullname, path, target=None):
            if path is None and (
                fullname == "ithute" or fullname.startswith("ithute_")
            ):
                spec = PathFinder.find_spec(fullname, [str(installed)])
                if spec is None:
                    raise ImportError("Product requires an undeclared Ithute package")
                return spec

    assert sys.flags.isolated
    sys.meta_path.insert(0, KitOnly)
    from fastapi.testclient import TestClient

    module = import_module("ithute_" + product)
    assert Path(module.__file__).resolve().is_relative_to(installed)
    app = module.create_app()
    if web is not None:
        from fastapi.staticfiles import StaticFiles

        app.mount("/", StaticFiles(directory=web, html=True))
    with TestClient(app, follow_redirects=False) as client:
        if web is not None:
            for name in ("index.html", "flutter_bootstrap.js", "main.dart.js"):
                response = client.get("/" if name == "index.html" else "/" + name)
                assert response.status_code == 200
                assert response.content == (web / name).read_bytes()
        if product == "accounting":
            assert client.get("/health").json() == {"status": "ok"}
            assert client.get("/api/v1/accounting/companies").status_code == 401
        elif product == "imail":
            # Unconfigured discovery must not start an IMAP provider.
            from cryptography.fernet import Fernet
            from ithute_imail.standalone.runtime import MailboxArchive

            archive = MailboxArchive(Fernet.generate_key())
            body = b"fixture"
            assert archive.open("local", archive.seal("local", body)) == body
        elif product == "office":
            from ithute_office.cloud import Snapshot

            for kind in ("docx", "xlsx", "pptx"):
                value = Snapshot(
                    kind=kind,
                    address="reader@example.invalid",
                    previous=0,
                    scope="a" * 64,
                    document="b" * 32,
                    title="Fixture",
                    pages=[dict(title="Page", text="Local", cells={})],
                )
                assert Snapshot.model_validate_json(value.model_dump_json()) == value
        else:
            response = client.get(f"/api/v1/{product}/session")
            assert response.status_code == 401
            assert "no-store" in response.headers["cache-control"]

    if tests is not None:
        # The reviewed source test fixtures never supply runtime libraries.
        # Keep KitOnly active for the complete suite, and count real skips.
        import unittest

        suite = unittest.defaultTestLoader.discover(str(tests))
        if not suite.countTestCases():
            raise ValueError("Empty installed product test suite")
        result = unittest.TextTestRunner(verbosity=1).run(suite)
        if not result.wasSuccessful():
            raise SystemExit(1)
        print(product, "installed candidate regressions:", result.testsRun,
              "cases,", len(result.skipped), "skipped", flush=True)


def inputs(package):
    """Only reviewed src-layout files and declarative build instructions."""
    manifest = package / "pyproject.toml"
    if any(p.is_symlink() for p in (package, package / "src", manifest)):
        raise ValueError("Linked build inputs")
    metadata = tomllib.loads(manifest.read_text())
    if (
        metadata["build-system"]["build-backend"] != "setuptools.build_meta"
        or "backend-path" in metadata["build-system"]
        or metadata["project"].get("dynamic")
    ):
        raise ValueError("Unexpected build inputs")
    files = []
    for path in (package / "src").rglob("*"):
        if path.is_symlink():
            raise ValueError("Linked build input")
        if (
            path.is_dir()
            or "__pycache__" in path.parts
            or any(part.endswith(".egg-info") for part in path.parts)
        ):
            continue
        if not path.is_file() or path.suffix not in {".py", ".toml", ".sql"}:
            raise ValueError("Unreviewed package input")
        files.append(path)
    if not files:
        raise ValueError("Empty source package")
    return metadata["project"], files


def check_install(destination, selected, sources, versions):
    packages = sorted(
        (dist.metadata["Name"], dist.version)
        for dist in distributions(path=[str(destination)])
    )
    if packages != sorted(
        ("ithute-" + name.replace("_", "-"), versions[name]) for name in selected
    ):
        raise ValueError("Unexpected installed distribution or version")
    expected = {}
    for name in selected:
        for path, content in sources[name].items():
            if path in expected:
                raise ValueError("Overlapping product files")
            expected[path] = content
    actual = {}
    for path in destination.rglob("*"):
        relative = path.relative_to(destination)
        if path.is_symlink():
            raise ValueError("Linked installation")
        if path.is_file() and not relative.parts[0].endswith(".dist-info"):
            actual[relative] = path.read_bytes()
    if expected != actual:
        raise ValueError("Installed files differ from the selected sources")
    return len(actual)


def build_wheels(temp, folders):
    """Build reviewed packages from disposable, isolated copies."""
    # No inherited application settings, indexes, credentials or session files.
    env = {"PATH": os.defpath, "HOME": str(temp), "PIP_CONFIG_FILE": os.devnull}
    pip = [
        sys.executable,
        "-I",
        "-m",
        "pip",
        "--disable-pip-version-check",
        "--no-cache-dir",
    ]
    sources, dependencies, versions = {}, {}, {}
    wheels = temp / "wheels"
    for name, package in folders.items():
        meta, files = inputs(package)
        if meta["name"] != "ithute-" + name.replace("_", "-"):
            raise ValueError("Unexpected package identity")
        versions[name] = meta["version"]
        dependencies[name] = []
        for requirement in meta["dependencies"]:
            if requirement.startswith("ithute-"):
                dep, sep, version = requirement.partition("==")
                key = dep.removeprefix("ithute-").replace("-", "_")
                if (
                    key not in ("document_engine", "shared")
                    or not sep
                    or version != versions.get(key)
                ):
                    raise ValueError("Unexpected Ithute dependency")
                dependencies[name].append(key)
        copy = temp / "build" / name
        copy.mkdir(parents=True)
        shutil.copyfile(package / "pyproject.toml", copy / "pyproject.toml")
        sources[name] = {}
        for path in files:
            dest = copy / path.relative_to(package)
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(path, dest)
            sources[name][path.relative_to(package / "src")] = dest.read_bytes()
    subprocess.run(
        [
            *pip,
            "wheel",
            "-q",
            "--no-index",
            "--no-deps",
            "--no-build-isolation",
            "-w",
            wheels,
            *(temp / "build" / name for name in folders),
        ],
        cwd=temp,
        env=env,
        check=True,
        timeout=240,
    )

    return wheels, sources, dependencies, versions


def verify(root, temp):
    products = tomllib.loads((root / "products/catalog.toml").read_text())["products"]
    assert len(products) == 14
    folders = {
        "shared": root / "shared/backend",
        "document_engine": root / "products/business_documents/engine",
    }
    for product in products:
        if not re.fullmatch("[a-z][a-z_]*", product) or product in folders:
            raise ValueError("Invalid product")
        folders[product] = root / "products" / product / "backend"
    wheels, sources, dependencies, versions = build_wheels(temp, folders)
    env = {"PATH": os.defpath, "HOME": str(temp), "PIP_CONFIG_FILE": os.devnull}
    pip = [
        sys.executable, "-I", "-m", "pip", "--disable-pip-version-check", "--no-cache-dir"
    ]
    for product in products:
        selected = [product, *dependencies[product]]
        destination = temp / "installed" / product
        work = temp / "empty" / product
        work.mkdir(parents=True)
        artifacts = []
        for name in selected:
            (wheel,) = wheels.glob("ithute_" + name + "-*.whl")
            artifacts.append(wheel)
        subprocess.run(
            [
                *pip,
                "install",
                "-q",
                "--no-index",
                "--no-deps",
                "--no-compile",
                "--target",
                destination,
                *artifacts,
            ],
            cwd=work,
            env=env,
            check=True,
            timeout=60,
        )
        count = check_install(destination, selected, sources, versions)
        subprocess.run(
            [
                sys.executable,
                "-I",
                Path(__file__).resolve(),
                "--probe",
                product,
                destination,
            ],
            cwd=work,
            env=env,
            check=True,
            timeout=60,
        )
        print(
            product, len(selected), "wheels", count, "verified files", flush=True
        )


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("Assertions required")
    if len(sys.argv) == 4 and sys.argv[1] == "--probe":
        probe(sys.argv[2], Path(sys.argv[3]))
    elif len(sys.argv) == 6 and sys.argv[1] == "--probe-web-tests":
        probe(sys.argv[2], Path(sys.argv[3]), Path(sys.argv[4]), Path(sys.argv[5]))
    elif len(sys.argv) == 1:
        with TemporaryDirectory(prefix="ithute-wheels-") as workspace:
            verify(Path(__file__).resolve().parents[2], Path(workspace))
    else:
        raise ValueError("Run without arguments")
