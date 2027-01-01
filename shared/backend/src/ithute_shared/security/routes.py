"""Account self-service and two-person product role changes."""

import re
import secrets
from time import time
from fastapi import Depends, HTTPException, Request, Response
from sqlalchemy import func, select
from ..login import fingerprint
from ..login.storage import accounts as a, sessions as s
from . import record
from .storage import devices as d, events, members, requests as r
from .receipt import decision_receipt


def install(app, access, login):
    policy = login.security
    base = f"/api/v1/{login.product}/tenants/{{tenant_id}}/security"

    def scope(
        request: Request,
        response: Response,
        tenant_id: str,
        grant=Depends(access.authenticate),
    ):
        response.headers["Cache-Control"] = "private, no-store"
        token = request.headers["authorization"].partition(" ")[2]
        if grant.tenant != tenant_id or not token.startswith(login.prefix):
            raise HTTPException(403, "Local product session required")
        return grant, fingerprint(token)

    def authorize(db, ctx, permission=None):
        grant, digest = ctx
        account = db.execute(
            select(a)
            .filter_by(tenant=grant.tenant, subject=grant.subject, active=True)
            .with_for_update()
        ).first()
        if not account or not db.scalar(
            select(s.c.account).where(
                s.c.account == account.id,
                s.c.fingerprint == digest,
                s.c.expires > int(time()),
                s.c.pending_until.is_(None),
            )
        ):
            raise HTTPException(401, "Session unavailable")
        if permission:
            trusted = db.scalar(
                select(d.c.verified).filter_by(account=account.id, fingerprint=digest)
            )
            if permission not in account.permissions or not trusted:
                raise HTTPException(403, "Verified security operator required")
        return account

    @app.get(base + "/sessions")
    def sessions(ctx=Depends(scope)):
        with policy.engine.begin() as db:
            actor = authorize(db, ctx)
            rows = db.execute(
                select(d, s.c.expires)
                .join(s, s.c.fingerprint == d.c.fingerprint)
                .where(d.c.account == actor.id, s.c.expires > int(time()))
                .order_by(d.c.issued.desc())
            )
            return [
                dict(
                    id=x.id,
                    device=x.device,
                    method=x.method,
                    issued=x.issued,
                    expires=x.expires,
                    current=x.fingerprint == ctx[1],
                    mfa=bool(x.verified),
                )
                for x in rows
            ]

    if access.review_other_sessions:

        def other_devices(db, actor, digest):
            # An untracked session must not be mistaken for a successful logout.
            rows = db.execute(
                select(d.c.id, s.c.fingerprint)
                .select_from(
                    s.outerjoin(
                        d,
                        (d.c.fingerprint == s.c.fingerprint)
                        & (d.c.account == s.c.account),
                    )
                )
                .where(
                    s.c.account == actor.id,
                    s.c.expires > int(time()),
                    s.c.pending_until.is_(None),
                )
                .limit(258)
            ).all()
            if (
                len(rows) > 257
                or not any(row.fingerprint == digest for row in rows)
                or any(not row.id for row in rows)
            ):
                raise HTTPException(409, "Reload active sessions")
            current = next(row.id for row in rows if row.fingerprint == digest)
            return current, [row for row in rows if row.fingerprint != digest]

        @app.get(base + "/session-status")
        def session_status(ctx=Depends(scope)):
            """Compare locally after a lost reply. Never infer the cause of absence."""
            with policy.engine.begin() as db:
                actor = authorize(db, ctx)
                current, others = other_devices(db, actor, ctx[1])
                return {
                    "product": login.product,
                    "tenant": actor.tenant,
                    "current": current,
                    "others": sorted(row.id for row in others),
                }

        @app.post(base + "/sign-out-others")
        def end_others(payload: dict, ctx=Depends(scope)):
            # Only opaque device IDs from the self-service listing are accepted.
            # Even a selective request must include the complete reviewed set.
            # Legacy clients send just sessions and sign out all other devices.
            reviewed = payload.get("sessions")
            ids = payload.get("selected", reviewed)

            def valid(keys):
                return (
                    isinstance(keys, list)
                    and 1 <= len(keys) <= 256
                    and all(isinstance(key, str) and len(key) == 32 for key in keys)
                    and len(set(keys)) == len(keys)
                )

            if (
                set(payload) not in ({"sessions"}, {"sessions", "selected"})
                or not valid(reviewed)
                or not valid(ids)
                or not set(ids).issubset(reviewed)
            ):
                raise HTTPException(422, "Select distinct active sessions")
            with policy.engine.begin() as db:
                actor = authorize(db, ctx)
                _, others = other_devices(db, actor, ctx[1])
                if {row.id for row in others} != set(reviewed):
                    raise HTTPException(409, "Reload active sessions")
                chosen = set(ids)
                targets = [row.fingerprint for row in others if row.id in chosen]
                removed = db.execute(
                    s.delete().where(
                        s.c.account == actor.id,
                        s.c.fingerprint != ctx[1],
                        s.c.fingerprint.in_(targets),
                    )
                )
                cleared = db.execute(
                    d.delete().where(d.c.account == actor.id, d.c.id.in_(ids))
                )
                if removed.rowcount != len(ids) or cleared.rowcount != len(ids):
                    raise HTTPException(409, "Reload active sessions")
                for key in ids:
                    record(
                        db,
                        actor.tenant,
                        "session.revoked",
                        actor.subject,
                        reference=key,
                    )
            return {
                "product": login.product,
                "tenant": actor.tenant,
                "revoked": sorted(ids),
            }

    @app.delete(base + "/sessions/{session_id}")
    def revoke(session_id: str, ctx=Depends(scope)):
        with policy.engine.begin() as db:
            actor = authorize(db, ctx)
            digest = db.scalar(
                select(d.c.fingerprint).filter_by(account=actor.id, id=session_id)
            )
            if not digest:
                raise HTTPException(404, "Unknown session")
            db.execute(s.delete().where(s.c.fingerprint == digest))
            db.execute(d.delete().where(d.c.id == session_id))
            record(
                db, actor.tenant, "session.revoked", actor.subject, reference=session_id
            )
        return {"revoked": True}

    @app.get(base + "/audit")
    def audit(before: int | None = None, ctx=Depends(scope)):
        with policy.engine.begin() as db:
            actor = authorize(db, ctx, "guard.audit")
            query = select(events).filter_by(tenant=actor.tenant)
            if before is not None:
                query = query.where(events.c.id < before)
            return [
                dict(x)
                for x in db.execute(
                    query.order_by(events.c.id.desc()).limit(100)
                ).mappings()
            ]

    @app.get(base + "/roles")
    def roles(ctx=Depends(scope)):
        with policy.engine.begin() as db:
            actor = authorize(db, ctx, "guard.audit")
            rows = db.execute(
                select(a.c.subject, members.c.role, members.c.permissions)
                .join(members, members.c.account == a.c.id)
                .where(
                    a.c.tenant == actor.tenant,
                    a.c.active.is_(True),
                    members.c.role != "",
                )
            )
            return {
                "catalog": policy.roles,
                "assignments": [dict(x) for x in rows.mappings()],
            }

    @app.get(base + "/requests")
    def pending(ctx=Depends(scope)):
        with policy.engine.begin() as db:
            actor = authorize(db, ctx, "guard.review")
            return [
                dict(x)
                for x in db.execute(
                    select(r)
                    .filter_by(tenant=actor.tenant, status="pending")
                    .where(r.c.expires > int(time()))
                ).mappings()
            ]

    @app.post(base + "/requests", status_code=201)
    def propose(payload: dict, ctx=Depends(scope)):
        target = payload.get("subject")
        role = payload.get("role")
        if (
            set(payload) != {"subject", "role"}
            or not isinstance(target, str)
            or not isinstance(role, str)
            or (role and role not in policy.roles)
        ):
            raise HTTPException(422, "Unknown role or target")
        with policy.engine.begin() as db:
            actor = authorize(db, ctx, "guard.request")
            if actor.subject == target:
                raise HTTPException(403, "Independent requester required")
            key = db.scalar(
                select(a.c.id).filter_by(
                    tenant=actor.tenant, subject=target, active=True
                )
            )
            if not key:
                raise HTTPException(404, "Unknown subject")
            version = db.scalar(select(members.c.version).filter_by(account=key)) or 0
            return {"id": enqueue(db, actor, target, role, version)}

    def enqueue(db, actor, target, role, version):
        ref = secrets.token_hex(16)
        db.execute(
            r.insert().values(
                id=ref,
                tenant=actor.tenant,
                requester=actor.subject,
                target=target,
                role=role,
                permissions=policy.roles.get(role, []),
                version=version,
                expires=int(time()) + 900,
                status="pending",
            )
        )
        record(db, actor.tenant, "role.requested", actor.subject, target, ref)
        return ref

    @app.post(base + "/role-proposals")
    def proposal(payload: dict, ctx=Depends(scope)):
        """Preview or submit. The check_pending envelope can only read an own match."""
        checking = "check_pending" in payload
        if checking:
            if (
                set(payload) != {"check_pending"}
                or type(payload["check_pending"]) is not dict
            ):
                raise HTTPException(422, "Expected one pending request check")
            payload = payload["check_pending"]
        target = payload.get("subject")
        if (
            not isinstance(target, str)
            or not target
            or not target.isprintable()
            or target != target.strip()
            or len(target) > 256
        ):
            raise HTTPException(422, "Expected a local subject")
        preview = not checking and set(payload) == {"subject"}
        if not preview and (
            set(payload)
            != {
                "product",
                "tenant",
                "requester",
                "subject",
                "current",
                "version",
                "history",
                "role",
                "permissions",
            }
            or type(payload["version"]) is not int
            or type(payload["history"]) is not int
            or not isinstance(payload["role"], str)
            or not isinstance(payload["permissions"], list)
        ):
            raise HTTPException(422, "Review the role and permissions first")
        with policy.engine.begin() as db:
            grant = ctx[0]
            # Use the same principal ordering as decisions, including reciprocal requests.
            people = dict(
                db.execute(
                    select(a.c.subject, a.c.id)
                    .where(
                        a.c.tenant == grant.tenant,
                        a.c.active.is_(True),
                        a.c.subject.in_([grant.subject, target]),
                    )
                    .order_by(a.c.id)
                    .with_for_update()
                )
                .tuples()
                .all()
            )
            actor = authorize(db, ctx, "guard.request")
            if actor.subject == target:
                raise HTTPException(403, "Independent requester required")
            if target not in people:
                raise HTTPException(404, "Unknown subject")
            member = db.execute(
                select(members).filter_by(account=people[target])
            ).first()
            history = select(r).filter_by(tenant=actor.tenant, target=target)
            if (
                checking
                and access.licenses is not None
                and not access.licenses.permits(actor.tenant, "guard.request")
            ):
                raise HTTPException(403, "Feature unavailable")
            now = int(time())
            pending_rows = db.execute(
                history.where(r.c.status == "pending", r.c.expires > now).limit(2)
            ).all()
            if not checking and pending_rows:
                raise HTTPException(409, "Another request is pending")
            view = dict(
                product=login.product,
                tenant=actor.tenant,
                requester=actor.subject,
                subject=target,
                current=member.role if member else "",
                version=member.version if member else 0,
                history=db.scalar(select(func.count()).select_from(history.subquery())),
            )
            if preview:
                return dict(view, catalog=policy.roles)
            role = payload["role"]
            rights = policy.roles.get(role) if role else []
            if checking:
                # Never return a queue or a decision. Require one additional record
                # since preview and the same manager, assignment and current policy.
                missing = HTTPException(
                    409,
                    "No matching pending proposal",
                    headers={"Cache-Control": "private, no-store"},
                )
                if len(pending_rows) != 1:
                    raise missing
                row = pending_rows[0]
                view["history"] -= 1
                if (
                    row.requester != actor.subject
                    or row.version != view["version"]
                    or role == view["current"]
                    or role != row.role
                    or rights is None
                    or rights != row.permissions
                    or payload != dict(view, role=role, permissions=rights)
                ):
                    raise missing
                audit_rows = db.execute(
                    select(events)
                    .where(
                        events.c.tenant == actor.tenant,
                        events.c.reference == row.id,
                        events.c.action.like("role.%"),
                    )
                    .limit(2)
                ).all()
                if (
                    len(audit_rows) != 1
                    or audit_rows[0].action != "role.requested"
                    or audit_rows[0].actor != actor.subject
                    or audit_rows[0].target != target
                    or not audit_rows[0].at <= now < row.expires
                ):
                    raise missing
                return dict(payload, id=row.id, status="pending")
            if (
                rights is None
                or role == view["current"]
                or payload != dict(view, role=role, permissions=rights)
            ):
                raise HTTPException(409, "Role or account changed. Review again")
            key = enqueue(db, actor, target, role, view["version"])
            return dict(payload, id=key, status="pending")

    # Only Security opts into this historical receipt surface.
    if login.product == "security":
        @app.get(base + "/requests/{key}/receipt")
        def receipt(key: str, ctx=Depends(scope)):
            """Read only the current independent reviewer's exact stored decision."""
            missing = HTTPException(
                404, "Decision receipt unavailable", headers={"Cache-Control": "private, no-store"}
            )
            if not re.fullmatch(r"[0-9a-f]{32}", key):
                raise missing
            with policy.engine.begin() as db:
                try:
                    actor = authorize(db, ctx, "guard.review")
                except HTTPException as exc:
                    raise HTTPException(exc.status_code, exc.detail,
                        headers={"Cache-Control": "private, no-store"}) from None
                if access.licenses is not None and not access.licenses.permits(actor.tenant, "guard.review"):
                    raise HTTPException(403, "Feature unavailable", headers={"Cache-Control": "private, no-store"})
                row = db.execute(
                    select(r).filter_by(id=key, tenant=actor.tenant)
                ).mappings().first()
                if not row:
                    raise missing
                history = db.execute(
                    select(events).where(
                        events.c.tenant == actor.tenant,
                        events.c.reference == key,
                        events.c.action.startswith("role."),
                    ).order_by(events.c.id).limit(3)
                ).mappings().all()
                try:
                    return decision_receipt(login.product, actor.tenant, actor.subject, row, history)
                except (ValueError, TypeError, KeyError):
                    raise missing from None

    @app.post(base + "/requests/{key}/decision")
    def decide(key: str, payload: dict, ctx=Depends(scope)):
        if set(payload) != {"approve"} or type(payload["approve"]) != bool:
            raise HTTPException(422, "Decision required")
        with policy.engine.begin() as db:
            grant = ctx[0]
            pending = db.execute(
                select(r).filter_by(id=key, tenant=grant.tenant)
            ).first()
            if not pending:
                raise HTTPException(404, "Unknown request")
            if grant.subject in (pending.requester, pending.target):
                raise HTTPException(403, "Independent reviewer required")
            # Lock all principals in a stable order before rechecking the decision.
            people = {
                x.subject: x
                for x in db.execute(
                    select(a)
                    .where(
                        a.c.tenant == grant.tenant,
                        a.c.subject.in_(
                            [grant.subject, pending.requester, pending.target]
                        ),
                    )
                    .order_by(a.c.id)
                    .with_for_update()
                )
            }
            actor = authorize(db, ctx, "guard.review")
            row = db.execute(
                select(r).filter_by(id=key, tenant=actor.tenant).with_for_update()
            ).one()
            if row.status != "pending" or row.expires <= int(time()):
                raise HTTPException(409, "Request no longer pending")
            status = "rejected"
            if payload["approve"]:
                target = people.get(row.target)
                maker = people.get(row.requester)
                if (
                    not target
                    or not target.active
                    or not maker
                    or not maker.active
                    or "guard.request" not in maker.permissions
                ):
                    raise HTTPException(409, "Membership changed")
                version = (
                    db.scalar(select(members.c.version).filter_by(account=target.id))
                    or 0
                )
                if (
                    version != row.version
                    or policy.roles.get(row.role, [] if not row.role else None)
                    != row.permissions
                ):
                    raise HTTPException(409, "Role changed")
                db.execute(members.delete().where(members.c.account == target.id))
                db.execute(
                    members.insert().values(
                        account=target.id,
                        role=row.role,
                        permissions=row.permissions,
                        version=version + 1,
                    )
                )
                status = "approved"
            db.execute(r.update().where(r.c.id == key).values(status=status))
            if status == "approved":
                policy.invalidate(db, target)
            record(db, actor.tenant, "role." + status, actor.subject, row.target, key)
            return {"status": status}
