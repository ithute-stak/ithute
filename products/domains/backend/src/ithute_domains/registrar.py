import re
import json
from fastapi import HTTPException
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import select

OPEN_STATUSES = {"pending", "processing"}
ALLOWED_OPERATIONS = {"register", "renew", "transfer_in"}
OWNER_STATUSES = {"pending", "processing", "completed", "failed", "canceled"}
DOMAIN_RE = re.compile(
    r"^(?=.{1,253}$)(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}$"
)


def _normalize_domain(value: str) -> str:
    raw = value.strip().lower().rstrip(".")
    if (
        not raw
        or "://" in raw
        or "/" in raw
        or "@" in raw
        or any(ch.isspace() for ch in raw)
    ):
        raise ValueError("Enter only a domain name, for example example.co.ls")
    try:
        ascii_name = raw.encode("idna").decode("ascii")
    except UnicodeError as exc:
        raise ValueError("Domain name is invalid") from exc
    if not DOMAIN_RE.fullmatch(ascii_name):
        raise ValueError("Domain name is invalid")
    return ascii_name


class DomainOrderCreate(BaseModel):
    domain_name: str = Field(min_length=4, max_length=253)
    operation: str = "register"
    years: int = Field(default=1, ge=1, le=10)

    @field_validator("domain_name")
    @classmethod
    def validate_domain(cls, value: str) -> str:
        return _normalize_domain(value)

    @field_validator("operation")
    @classmethod
    def validate_operation(cls, value: str) -> str:
        normalized = value.strip().lower()
        if normalized not in ALLOWED_OPERATIONS:
            raise ValueError("operation must be register, renew or transfer_in")
        return normalized


class OwnerDomainOrderPatch(BaseModel):
    status: str
    provider: str | None = Field(default=None, max_length=40)
    provider_order_id: str | None = Field(default=None, max_length=120)
    response: dict | None = None

    @field_validator("status")
    @classmethod
    def validate_status(cls, value: str) -> str:
        normalized = value.strip().lower()
        if normalized not in OWNER_STATUSES:
            raise ValueError("Unsupported domain order status")
        return normalized


def _out(row) -> dict:
    response = None
    if row.response_json:
        try:
            response = json.loads(row.response_json)
        except json.JSONDecodeError:
            response = {"message": row.response_json}
    return {
        "id": str(row.id),
        "tenant_id": str(row.tenant_id),
        "domain_name": row.domain_name,
        "operation": row.operation,
        "years": row.years,
        "provider": row.provider,
        "provider_order_id": row.provider_order_id,
        "status": row.status,
        "response": response,
        "created_by_user_id": str(row.created_by_user_id),
        "created_at": row.created_at.isoformat() if row.created_at else None,
    }


def request_order(
    db, tenant_id, current, payload, *, models, entitlement_decision, audit, request_id=None, commit=True
):
    domain_name = payload.domain_name

    duplicate = db.scalar(
        select(models.DomainOrder).where(
            models.DomainOrder.tenant_id == tenant_id,
            models.DomainOrder.domain_name == domain_name,
            models.DomainOrder.operation == payload.operation,
            models.DomainOrder.status.in_(OPEN_STATUSES),
        )
    )
    if duplicate is not None:
        raise HTTPException(
            status_code=409,
            detail="An open order already exists for this domain and operation",
        )

    managed_domain = db.scalar(
        select(models.Domain).where(
            models.Domain.tenant_id == tenant_id,
            models.Domain.ascii_name == domain_name,
            models.Domain.status != models.DomainStatus.archived,
        )
    )

    if payload.operation == "renew" and managed_domain is None:
        raise HTTPException(
            status_code=409,
            detail="Renewal requires the domain to already be managed by this organization",
        )

    if payload.operation in {"register", "transfer_in"} and managed_domain is None:
        decision = entitlement_decision(db, tenant_id, "domain")
        if not decision.get("allowed"):
            raise HTTPException(
                status_code=409,
                detail=str(decision.get("reason") or "Domain package limit reached"),
            )

    row = models.DomainOrder(
        tenant_id=tenant_id,
        domain_name=domain_name,
        operation=payload.operation,
        years=payload.years,
        provider="manual",
        status="pending",
        response_json=json.dumps(
            {
                "message": "Order accepted by Ithute. External registrar automation is not configured yet; fulfillment remains pending until processed by the platform owner.",
                "registrar_automation": False,
            }
        ),
        created_by_user_id=current.id,
    )
    if request_id is not None:
        row.id = request_id
    db.add(row)
    db.flush()
    audit(
        db,
        tenant_id,
        current,
        "domain.order.create",
        row,
        {"operation": row.operation, "domain": row.domain_name, "years": row.years},
    )
    if commit:
        db.commit()
    else:
        db.flush()
    db.refresh(row)
    return _out(row)


def change_order(db, row, current, payload, audit):
    if row.status in {"completed", "canceled"} and payload.status not in {row.status}:
        raise HTTPException(
            status_code=409,
            detail="Completed or canceled domain orders cannot be reopened",
        )
    row.status = payload.status
    if payload.provider is not None:
        row.provider = payload.provider.strip().lower() or "manual"
    if payload.provider_order_id is not None:
        row.provider_order_id = payload.provider_order_id.strip() or None
    if payload.response is not None:
        row.response_json = json.dumps(payload.response, sort_keys=True)
    audit(
        db,
        row.tenant_id,
        current,
        "domain.order.status",
        row,
        {"status": row.status, "provider": row.provider},
    )
    db.commit()
    db.refresh(row)
    return _out(row)
