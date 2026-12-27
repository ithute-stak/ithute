"""Corporate books. Existing finance viewers can read, admins can write."""

from contextlib import contextmanager
from datetime import date
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.api.deps import require_platform_owner
from app.db.session import get_db
from app.models import User
from app.models.general_ledger import Account, Journal
from app.services import finance_posting as autopost
from app.services import general_ledger as gl

router = APIRouter(prefix="/finance/general-ledger", tags=["general-ledger"])
DB = Annotated[Session, Depends(get_db)]
Actor = Annotated[User, Depends(require_platform_owner)]


@contextmanager
def transaction(db):
    try:
        yield
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(
            409, "Conflicting account, journal reference, reversal or period"
        ) from exc
    except Exception:
        db.rollback()
        raise


@router.get("/accounts")
def accounts(db: DB, current: Actor):
    return db.scalars(select(Account).order_by(Account.code)).all()


@router.post("/accounts")
def import_chart(chart: gl.Chart, db: DB, current: Actor):
    with transaction(db):
        gl.add_accounts(db, chart, current.id)
    return {"created": len(chart.accounts)}


@router.put("/accounts/{code}")
def edit_account(code: gl.Code, payload: gl.AccountEdit, db: DB, current: Actor):
    with transaction(db):
        row = gl.account_for(db, code, lock=True)
        before = {"name": row.name, "active": row.active}
        row.name, row.active = payload.name, payload.active
        gl.audit(
            db,
            current.id,
            "updated",
            "gl_account",
            code,
            {"before": before, "after": payload.model_dump()},
        )
    return {"code": code, **payload.model_dump()}


@router.post("/journals")
def post_journal(entry: gl.Entry, db: DB, current: Actor):
    if entry.reference.startswith(autopost.PREFIX):
        raise HTTPException(409, "Reserved finance reference")
    with transaction(db):
        key = gl.post(db, entry, current.id)
    return {"id": key}


@router.post("/journals/{key}/reverse")
def reverse_journal(key: UUID, header: gl.Header, db: DB, current: Actor):
    if header.reference.startswith(autopost.PREFIX) or gl.journal_for(
        db, key
    ).reference.startswith(autopost.PREFIX):
        raise HTTPException(
            409, "Correct automatic journals through their source documents"
        )
    with transaction(db):
        reversal = gl.reverse(db, key, header, current.id)
    return {"id": reversal}


@router.get("/journals")
def journals(
    db: DB,
    current: Actor,
    offset: int = Query(0, ge=0),
    limit: int = Query(50, ge=1, le=500),
    reference: str | None = None,
):
    query = select(Journal)
    if reference is not None:
        query = query.where(Journal.reference == reference)
    return db.scalars(
        query.order_by(
            Journal.posted_on.desc(), Journal.created_at.desc(), Journal.id.desc()
        )
        .offset(offset)
        .limit(limit)
    ).all()


@router.get("/journals/{key}")
def journal(key: UUID, db: DB, current: Actor):
    return {"journal": gl.journal_for(db, key), "lines": gl.lines_for(db, key)}


@router.get("/accounts/{code}/ledger")
def ledger(
    code: gl.Code,
    start: date,
    end: date,
    db: DB,
    current: Actor,
    offset: int = Query(0, ge=0),
    limit: int = Query(100, ge=1, le=500),
):
    return gl.movements(db, code, start, end, offset, limit)


@router.get("/posting-rules")
def read_rules(db: DB, current: Actor):
    return autopost.current_policy(db)


@router.put("/posting-rules")
def save_rules(policy: autopost.Policy, db: DB, current: Actor):
    with transaction(db):
        saved = autopost.configure(db, policy, current.id)
    return saved
