"""Check standalone source kits in memory. No upload or release."""

from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import tomllib
from zipfile import ZipFile

from package_product import build, git


def verify(root, revision, product):
    output = BytesIO()
    build(root, revision, product, output)
    with ZipFile(output) as archive:
        manifest = json.loads(archive.read("manifest.json"))
        assert manifest["revision"] == revision and manifest["product"] == product
        assert sorted(archive.namelist()) == sorted(
            [*manifest["sha256"], "manifest.json"]
        )
        prefix = "products/" + product + "/"
        config = tomllib.loads(archive.read(prefix + "backend/pyproject.toml").decode())
        needs_engine = any(
            dep.startswith("ithute-document-engine==")
            for dep in config["project"]["dependencies"]
        )
        roots = [
            prefix + "backend/",
            prefix + "frontend/",
            prefix + "contracts/",
            "shared/backend/",
            "shared/frontend/",
        ]
        contracts = git(
            root, "ls-tree", "-rz", "--name-only", revision, "--", prefix + "contracts"
        )
        for name in contracts.decode().split("\0"):
            if name:
                assert name in archive.namelist()
        if needs_engine:
            roots.append("products/business_documents/engine/")
        assert any(
            name.startswith(prefix + "backend/src/") for name in archive.namelist()
        )
        for path, digest in manifest["sha256"].items():
            assert path.startswith(tuple(roots)) and not path.startswith(
                prefix + "frontend/integrated/"
            )
            assert sha256(archive.read(path)).hexdigest() == digest


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("Assertions required")
    root = Path(__file__).resolve().parents[2]
    revision = git(root, "rev-parse", "--verify", "HEAD^{commit}").decode().strip()
    products = tomllib.loads(
        git(root, "cat-file", "blob", revision + ":products/catalog.toml").decode()
    )["products"]
    assert len(products) == 14
    for name in products:
        verify(root, revision, name)
        print("Verified isolated source kit", name)
