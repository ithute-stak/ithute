"""Check legacy Finance in the disposable backend runner, outside the product."""

import ast
import hashlib
import json
import os
import re
import sys
from pathlib import Path

from compare import outcomes

ROOT = Path(__file__).resolve().parents[2]
BASELINE = Path(__file__).with_suffix(".json")


def digest(data):
    return hashlib.sha256(data).hexdigest()


def snapshot(schema, report):
    operations = {}
    components = {}
    pending = set()

    def record(value):
        raw = json.dumps(value, sort_keys=True)
        pending.update(re.findall(r'"#/components/schemas/([^"]+)"', raw))
        return digest(raw.encode())

    for path, item in schema["paths"].items():
        if path.split("/")[:4] == ["", "api", "v1", "finance"]:
            for method, operation in item.items():
                operations[f"{method.upper()} {path}"] = record(operation)
    while pending:
        name = pending.pop()
        if name not in components:
            components[name] = record(schema["components"]["schemas"][name])

    backend = ROOT / "apps/backend"
    models = backend / "app/models"
    tables = {}
    for file in [*models.glob("finance*.py"), models / "general_ledger.py"]:
        for node in ast.parse(file.read_text()).body:
            if isinstance(node, ast.ClassDef):
                for field in node.body:
                    if (
                        isinstance(field, ast.Assign)
                        and ast.unparse(field.targets[0]) == "__tablename__"
                    ):
                        tables[ast.literal_eval(field.value)] = digest(
                            ast.dump(node).encode()
                        )
    migrations = {
        f.name: digest(f.read_bytes())
        for f in (backend / "alembic/versions").glob("*.py")
        if re.search("finance|ledger|imail_accounting", f.name)
    }
    cases = {
        name: result
        for name, result in outcomes(report).items()
        if re.search(
            "billing|finance|ledger|accounting|quotation|commercial|payment|ipay|dpo|invoice",
            name.split("::")[0],
        )
    }
    pages = {
        str(p.relative_to(ROOT)): True
        for p in (ROOT / "apps/frontend/app").glob("finance*/**/page.tsx")
    }
    return {
        "operations": operations,
        "schemas": components,
        "models": tables,
        "migrations": migrations,
        "tests": cases,
        "pages": pages,
    }


def check(actual):
    expected = json.loads(BASELINE.read_text())
    errors = []
    for group, records in expected.items():
        for key in records.keys() | actual[group].keys():
            if records.get(key) != actual[group].get(key):
                if (
                    group == "tests"
                    and key not in records
                    and actual[group][key] == "pass"
                ):
                    continue
                errors.append(f"{group}: {key}")
    if errors:
        raise SystemExit("Review Finance baseline drift\n" + "\n".join(sorted(errors)))
    print("Finance baseline matched", {k: len(v) for k, v in actual.items()})


if __name__ == "__main__":
    if os.getenv("ENVIRONMENT") != "test" or os.getenv("DATABASE_URL") != (
        "postgresql+psycopg://regression@127.0.0.1:55433/postgres"
    ):
        raise SystemExit("Use scripts/regression/backend.sh with its isolated database")
    sys.path.insert(0, str(ROOT / "apps/backend"))
    from app.main import app

    check(snapshot(app.openapi(), sys.argv[1]))
