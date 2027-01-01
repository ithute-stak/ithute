"""Optional tenant-private catalog amendment proposals; no publication or billing."""
from uuid import UUID

from fastapi import Depends, HTTPException, Query, Response

from . import database
from .catalog_proposal_terms import TERM_KEYS, review, uuid_text, validate_terms, verify_review
from .plan_drafts import _catalog, _terms

def provision(engine):
    """Explicit optional one-time addition; never called at server startup."""
    database.provision_catalog_proposals(engine)


def error(status):
    return HTTPException(status, {
        403: "Catalog proposal permission required", 404: "Catalog proposal unavailable",
        409: "Review current catalog terms again", 422: "Invalid catalog proposal",
        503: "Catalog proposal storage unavailable",
    }[status], headers={"Cache-Control": "private, no-store"})


_UNREAD = object()


def _result(db, row, choice=_UNREAD):
    try:
        value = verify_review(row.snapshot)
        if (value["tenant_id"], value["proposal_id"]) != (str(row.tenant_id), str(row.proposal_id)):
            raise ValueError()
        if choice is _UNREAD:
            choice = database.catalog_decision(db, row.tenant_id, row.proposal_id)
        if choice is not None and (choice.reviewer == value["requester"] or
                                  choice.review != value["review"] or
                                  choice.outcome not in ("approved", "rejected") or not choice.reviewer):
            raise ValueError()
    except (KeyError, TypeError, ValueError):
        raise error(409) from None
    return {**value, "status": choice.outcome if choice else "pending",
            "reviewer": choice.reviewer if choice else None}


def _source(service, db, source_id):
    plan = _catalog(service, db).get(source_id)
    if plan is None:
        raise error(409)
    return {"code": plan.code, "name": plan.name, "currency": plan.currency,
            "terms_digest": _terms(plan)}


def _new_review(service, db, tenant, actor, terms):
    try:
        terms = validate_terms(terms)
        return review(str(tenant), actor, _source(service, db, terms["source_plan_id"]), terms)
    except (KeyError, ValueError, TypeError):
        raise error(422) from None


def _id(value):
    try:
        return UUID(uuid_text(value))
    except (TypeError, ValueError, AttributeError):
        raise error(422) from None


def install(app, prefix, access, sessions, service):
    path = prefix + "/catalog-proposals"

    def manager(response: Response, grant=Depends(access.require("billing.manage"))):
        response.headers["Cache-Control"] = "private, no-store"
        try:
            tenant = UUID(uuid_text(grant.tenant))
        except (ValueError, TypeError):
            raise error(403) from None
        if ("billing.read" not in grant.permissions or
                (access.licenses is not None and
                 not access.licenses.permits(grant.tenant, "billing.read"))):
            raise error(403)
        return tenant, grant.subject

    # These endpoints never call the meter, payment rails, host catalog
    # administration, or subscription services.
    @app.get(path)
    def index(ctx=Depends(manager)):
        tenant, actor = ctx
        try:
            with database.draft_transaction(sessions) as db:
                plans = _catalog(service, db)
                rows = database.recent_catalog_proposals(db, tenant)
                choices = database.catalog_decisions_for(db, tenant, [row.proposal_id for row in rows])
                return {"product": "billing", "tenant_id": str(tenant), "actor": actor,
                        "plans": [{"source_plan_id": ident, "name": plan.name,
                                   "code": plan.code, "currency": plan.currency}
                                  for ident, plan in plans.items()],
                        "items": [_result(db, row, choices.get(row.proposal_id)) for row in rows]}
        except database.DraftStorageError:
            raise error(503) from None

    @app.get(path + "/preview")
    def preview(source_plan_id: str, name: str, monthly_minor: int = Query(ge=0),
                mailboxes: int = Query(ge=0), domains: int = Query(ge=0),
                minimum_months: int = Query(ge=0), ctx=Depends(manager)):
        tenant, actor = ctx
        try:
            with database.draft_transaction(sessions) as db:
                return _new_review(service, db, tenant, actor,
                    dict(source_plan_id=source_plan_id, name=name, monthly_minor=monthly_minor,
                         mailboxes=mailboxes, domains=domains, minimum_months=minimum_months))
        except database.DraftStorageError:
            raise error(503) from None

    @app.get(path + "/receipt")
    def receipt(proposal_id: str, ctx=Depends(manager)):
        tenant, _ = ctx
        try:
            with database.draft_transaction(sessions) as db:
                row = database.catalog_proposal(db, tenant, _id(proposal_id))
                if row is None:
                    raise error(404)
                return _result(db, row)
        except database.DraftStorageError:
            raise error(503) from None

    @app.post(path)
    def save(payload: dict, ctx=Depends(manager)):
        tenant, actor = ctx
        operation = payload.get("operation")
        expected = (TERM_KEYS | {"operation", "proposal_id", "review"} if operation == "submit"
                    else {"operation", "proposal_id", "review", "decision"})
        if set(payload) != expected or operation not in ("submit", "decide"):
            raise error(422)
        ident = _id(payload["proposal_id"])
        try:
            if operation == "submit":
                terms = validate_terms({key: payload[key] for key in TERM_KEYS})
            else:
                outcome = payload["decision"]
                if outcome not in ("approved", "rejected"):
                    raise ValueError()
        except (TypeError, ValueError):
            raise error(422) from None
        try:
            with database.draft_transaction(sessions) as db:
                row = database.catalog_proposal(db, tenant, ident)
                if operation == "submit":
                    if row is None:
                        checked = _new_review(service, db, tenant, actor, terms)
                        if (checked["proposal_id"], checked["review"]) != (str(ident), payload["review"]):
                            raise error(409)
                        database.append_catalog_proposal(db, tenant, ident, checked)
                        row = database.catalog_proposal(db, tenant, ident)
                    if row is None:
                        raise error(409)
                    result = _result(db, row)
                    if (result["requester"] != actor or result["review"] != payload["review"] or
                            any(result[key] != terms[key] for key in TERM_KEYS)):
                        raise error(409)
                    return result
                if row is None:
                    raise error(404)
                result = _result(db, row)
                if result["requester"] == actor:
                    raise error(403)
                if result["review"] != payload["review"]:
                    raise error(409)
                if result["status"] == "pending":
                    if outcome == "approved" and result["source"] != _source(service, db, result["source_plan_id"]):
                        raise error(409)
                    database.append_catalog_decision(db, tenant, ident, actor, outcome, result["review"])
                    result = _result(db, row)
                if result["status"] != outcome or result["reviewer"] != actor:
                    raise error(409)
                return result
        except database.DraftStorageError:
            raise error(503) from None
