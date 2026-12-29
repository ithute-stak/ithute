"""Build an offline source kit from one committed product. Never deploys."""

import argparse
from hashlib import sha256
import json
from pathlib import Path, PurePosixPath
import re
import subprocess
import tomllib
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo


def git(root, *args):
    return subprocess.check_output(["git", "-C", str(root), *args])


def sources(root, tree, product):
    def read(path):
        return git(root, "cat-file", "blob", tree + ":" + path)

    catalog = tomllib.loads(read("products/catalog.toml").decode())["products"]
    if not re.fullmatch("[a-z][a-z0-9_]*", product) or product not in catalog:
        raise ValueError("Unknown product")
    prefix = "products/" + product + "/"
    api = prefix + "backend/pyproject.toml"
    web = prefix + "frontend/pubspec.yaml"
    dependencies = tomllib.loads(read(api).decode())["project"]["dependencies"]
    roots = [
        prefix + "backend",
        prefix + "frontend",
        prefix + "contracts",
        "shared/backend",
        "shared/frontend",
    ]
    required = {
        api,
        web,
        prefix + "frontend/lib/main.dart",
        "shared/backend/pyproject.toml",
        "shared/frontend/pubspec.yaml",
    }
    if any(dep.startswith("ithute-document-engine==") for dep in dependencies):
        roots.append("products/business_documents/engine")
        required.add(roots[-1] + "/pyproject.toml")
    entries = git(root, "ls-tree", "-rz", tree, "--", *roots)
    seen = set()
    for item in entries.split(b"\0"):
        if not item:
            continue
        meta, name = item.decode().split("\t", 1)
        mode, kind, oid = meta.split()
        if name.startswith(prefix + "frontend/integrated/"):
            continue
        path = PurePosixPath(name)
        if (
            mode not in {"100644", "100755"}
            or kind != "blob"
            or name.casefold() in seen
            or "\\" in name
            or ":" in name
            or not name.isprintable()
            or any(
                p.startswith(".") or p in {"node_modules", "build", "__pycache__"}
                for p in path.parts
            )
            or path.suffix.lower()
            not in {
                ".py",
                ".toml",
                ".sql",
                ".sh",
                ".dart",
                ".yaml",
                ".html",
                ".webp",
                ".png",
                ".ttf",
                ".txt",
                ".conf",
                ".lock",
                ".css",
                ".js",
                ".md",
                ".json",
                ".ts",
                ".mjs",
            }
        ):
            raise ValueError("Unsupported source entry: " + name)
        seen.add(name.casefold())
        required.discard(name)
        yield name, int(mode, 8), git(root, "cat-file", "blob", oid)
    if required:
        raise ValueError("Incomplete product kit")


def build(root, tree, product, output):
    hashes = {}

    def write(name, mode, data):
        entry = ZipInfo(name)
        entry.create_system = 3
        entry.external_attr = mode << 16
        archive.writestr(entry, data, compress_type=ZIP_DEFLATED)

    with ZipFile(output, "w") as archive:
        for name, mode, data in sources(root, tree, product):
            hashes[name] = sha256(data).hexdigest()
            write(name, mode, data)
        manifest = {"product": product, "revision": tree, "sha256": hashes}
        write("manifest.json", 0o100644, json.dumps(manifest, sort_keys=True).encode())


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("product")
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[2]
    revision = git(root, "rev-parse", "--verify", "HEAD^{commit}").decode().strip()
    with args.output.open("xb") as output:
        try:
            build(root, revision, args.product, output)
        except BaseException:
            args.output.unlink()
            raise


if __name__ == "__main__":
    main()
