"""Independent, permission-scoped numeric reports with fixed export columns."""

import csv
from dataclasses import dataclass
from io import StringIO
import re
from time import time

from fastapi import Depends, HTTPException, Response
from fastapi.responses import JSONResponse
from sqlalchemy import func, select
from sqlalchemy.exc import SQLAlchemyError


@dataclass(frozen=True, slots=True)
class Summary:
    product: str
    tenant: str
    subject: str
    metrics: dict[str, int]


def document_summary(storage):
    from .documents import versions

    def report(grant):
        with storage.engine.connect() as db:
            count, revisions, total = db.execute(
                select(
                    func.count(versions.c.document.distinct()),
                    func.count(),
                    func.sum(versions.c.size),
                ).where(*storage._scope(grant))
            ).one()
        return Summary(
            storage.product,
            grant.tenant,
            grant.subject,
            {
                "documents": count,
                "versions": revisions,
                "stored_bytes": int(total or 0),
            },
        )

    return report


def inbox_summary(inbox):
    from .login.notices import notices
    from .login.storage import accounts

    def report(grant):
        if inbox.login.product != grant.product:
            raise ValueError("Wrong inbox")
        with inbox.login.engine.connect() as db:
            total, seen = db.execute(
                select(func.count(), func.count(notices.c.read_at))
                .select_from(notices.join(accounts, notices.c.account == accounts.c.id))
                .where(
                    accounts.c.tenant == grant.tenant,
                    accounts.c.subject == grant.subject,
                    accounts.c.active.is_(True),
                    notices.c.visible.is_(True),
                )
            ).one()
        return Summary(
            inbox.login.product,
            grant.tenant,
            grant.subject,
            {"notices": total, "unread": total - seen},
        )

    return report


def install(app, name, source, *, permissions):
    if not re.fullmatch(r"[a-z][a-z0-9_]{0,62}", name) or not callable(source):
        raise ValueError("Invalid report")
    if (
        not isinstance(permissions, (list, tuple))
        or not permissions
        or not all(isinstance(p, str) and p for p in permissions)
    ):
        raise ValueError("Explicit source permissions required")
    access = app.state.access
    headers = {
        "Cache-Control": "private, no-store",
        "X-Content-Type-Options": "nosniff",
    }
    base = f"/api/v1/{access.product}/tenants/{{tenant_id}}/reports/{name}"
    scope = Depends(access.require(access.product + ".reports.read"))

    def collect(grant):
        if any(
            permission not in grant.permissions
            or (
                access.licenses is not None
                and not access.licenses.permits(grant.tenant, permission)
            )
            for permission in permissions
        ):
            raise HTTPException(403, "Access denied", headers=headers)
        try:
            result = source(grant)
            if not isinstance(result, Summary) or (
                result.product,
                result.tenant,
                result.subject,
            ) != (grant.product, grant.tenant, grant.subject):
                raise ValueError("Scope mismatch")
            if not isinstance(result.metrics, dict) or len(result.metrics) > 100:
                raise ValueError("Invalid metrics")
            values = dict(result.metrics)
            for key, value in values.items():
                if (
                    not isinstance(key, str)
                    or not re.fullmatch(r"[a-z][a-z0-9_]{0,62}", key)
                    or type(value) is not int
                    or not 0 <= value < 2**63
                ):
                    raise ValueError("Invalid metric")
            return values
        except (OSError, ValueError, SQLAlchemyError):
            raise HTTPException(503, "Report unavailable", headers=headers) from None

    @app.get(base, name="summary_" + name)
    def summary(grant=scope):
        return JSONResponse(
            {
                "product": grant.product,
                "tenant": grant.tenant,
                "report": name,
                "metrics": collect(grant),
                "generated_at": int(time()),
            },
            headers=headers,
        )

    @app.get(base + ".csv", name="export_" + name)
    def export(grant=scope):
        output = StringIO()
        writer = csv.writer(output)
        writer.writerow(["metric", "value"])
        writer.writerows(sorted(collect(grant).items()))
        return Response(
            output.getvalue(),
            media_type="text/csv",
            headers={
                **headers,
                "Content-Disposition": f'attachment; filename="{name}.csv"',
            },
        )
