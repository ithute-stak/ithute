"""Keep public component IDs stable when moving business models between packages."""

from fastapi import FastAPI

_COMPONENTS = {
    "ithute_office__cloud__models__Document": "app__services__office_cloud__Document",
    "ithute_imail__business__documents__Line": "app__services__ithute_docs__Line",
    "ithute_imail__business__documents__Document": "app__services__ithute_docs__Document",
    "ithute_imail__business__accounting__Entry": "app__services__imail_accounting__Entry",
    "ithute_imail__business__reports__Selection": "app__services__imail_reports__Selection",
    "ithute_imail__business__payroll__Selection": "app__services__imail_payroll_report__Selection",
}


def _update_refs(value, refs):
    if isinstance(value, list):
        for item in value:
            _update_refs(item, refs)
    elif isinstance(value, dict):
        for key, item in value.items():
            if key == "$ref" and isinstance(item, str) and item in refs:
                value[key] = refs[item]
            elif isinstance(item, (list, dict)):
                _update_refs(item, refs)


def preserve_business_schema(app: FastAPI, *, dedicated: bool = False) -> None:
    generate = app.openapi

    def openapi():
        schema = generate()
        models = schema.get("components", {}).get("schemas", {})
        changes = {k: v for k, v in _COMPONENTS.items() if k in models}
        # Without the other products FastAPI emits unqualified model names.
        # Restrict these aliases to the dedicated mail application.
        if dedicated:
            for qualified, public in _COMPONENTS.items():
                short = qualified.rsplit("__", 1)[-1]
                if short in {"Entry", "Line"} and short in models:
                    changes[short] = public
            if "Document" in models:
                # With Office disabled only the business document remains.
                changes["Document"] = _COMPONENTS[
                    "ithute_imail__business__documents__Document"
                ]
        if not changes:
            return schema
        if models.keys() & set(changes.values()):
            raise ValueError("Conflicting iMail business schema names")
        prefix = "#/components/schemas/"
        _update_refs(schema, {prefix + k: prefix + v for k, v in changes.items()})
        for current, original in changes.items():
            models[original] = models.pop(current)
        return schema

    app.openapi = openapi
