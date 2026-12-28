"""Mailbox-scoped saved Compose templates and named signatures."""

import json
from datetime import datetime, timezone
from typing import Annotated
from uuid import uuid4

from fastapi import Cookie, HTTPException
from pydantic import BaseModel, Field


class ComposeTemplateIn(BaseModel):
    name: str = Field(min_length=2, max_length=120)
    subject: str = Field(default="", max_length=998)
    body_text: str = Field(default="", max_length=2_000_000)
    body_html: str = Field(default="", max_length=2_000_000)


class ComposeSignatureIn(BaseModel):
    name: str = Field(min_length=2, max_length=120)
    html: str = Field(default="", max_length=20_000)
    is_default: bool = False


def hash_key(owner: str, collection: str) -> str:
    return f"webmail:compose:{owner}:{collection}"


def decode_rows(raw: dict) -> list[dict]:
    rows: list[dict] = []
    for key, value in raw.items():
        row_id = key.decode() if isinstance(key, bytes) else str(key)
        text = value.decode() if isinstance(value, bytes) else str(value)
        try:
            payload = json.loads(text)
        except (TypeError, ValueError):
            continue
        payload["id"] = row_id
        rows.append(payload)
    return rows


def put(redis, owner: str, collection: str, row_id: str, payload: dict) -> dict:
    redis().hset(
        hash_key(owner, collection), row_id, json.dumps(payload, separators=(",", ":"))
    )
    return {"id": row_id, **payload}


def remove(redis, owner: str, collection: str, row_id: str) -> None:
    deleted = int(redis().hdel(hash_key(owner, collection), row_id) or 0)
    if not deleted:
        raise HTTPException(status_code=404, detail="Item not found")


def register(router, *, cookie, mailbox_key, redis):
    @router.get("/compose-templates")
    def list_templates(token: Annotated[str | None, Cookie(alias=cookie)] = None):
        owner = mailbox_key(token)
        rows = decode_rows(redis().hgetall(hash_key(owner, "templates")))
        rows.sort(key=lambda row: str(row.get("name") or "").lower())
        return {"items": rows}

    @router.post("/compose-templates", status_code=201)
    def create_template(
        payload: ComposeTemplateIn,
        token: Annotated[str | None, Cookie(alias=cookie)] = None,
    ):
        owner = mailbox_key(token)
        row_id = str(uuid4())
        row = payload.model_dump()
        row["name"] = " ".join(payload.name.split())
        row["created_at"] = datetime.now(timezone.utc).isoformat()
        return put(redis, owner, "templates", row_id, row)

    @router.put("/compose-templates/{template_id}")
    def update_template(
        template_id: str,
        payload: ComposeTemplateIn,
        token: Annotated[str | None, Cookie(alias=cookie)] = None,
    ):
        owner = mailbox_key(token)
        if not redis().hexists(hash_key(owner, "templates"), template_id):
            raise HTTPException(status_code=404, detail="Template not found")
        row = payload.model_dump()
        row["name"] = " ".join(payload.name.split())
        row["updated_at"] = datetime.now(timezone.utc).isoformat()
        return put(redis, owner, "templates", template_id, row)

    @router.delete("/compose-templates/{template_id}", status_code=204)
    def delete_template(
        template_id: str, token: Annotated[str | None, Cookie(alias=cookie)] = None
    ):
        remove(redis, mailbox_key(token), "templates", template_id)

    @router.get("/compose-signatures")
    def list_signatures(token: Annotated[str | None, Cookie(alias=cookie)] = None):
        owner = mailbox_key(token)
        rows = decode_rows(redis().hgetall(hash_key(owner, "signatures")))
        rows.sort(
            key=lambda row: (
                not bool(row.get("is_default")),
                str(row.get("name") or "").lower(),
            )
        )
        return {"items": rows}

    @router.post("/compose-signatures", status_code=201)
    def create_signature(
        payload: ComposeSignatureIn,
        token: Annotated[str | None, Cookie(alias=cookie)] = None,
    ):
        owner = mailbox_key(token)
        store = redis()
        key = hash_key(owner, "signatures")
        if payload.is_default:
            for item in decode_rows(store.hgetall(key)):
                item["is_default"] = False
                row_id = str(item.pop("id"))
                store.hset(key, row_id, json.dumps(item, separators=(",", ":")))
        row_id = str(uuid4())
        row = payload.model_dump()
        row["name"] = " ".join(payload.name.split())
        row["created_at"] = datetime.now(timezone.utc).isoformat()
        return put(redis, owner, "signatures", row_id, row)

    @router.put("/compose-signatures/{signature_id}")
    def update_signature(
        signature_id: str,
        payload: ComposeSignatureIn,
        token: Annotated[str | None, Cookie(alias=cookie)] = None,
    ):
        owner = mailbox_key(token)
        store = redis()
        key = hash_key(owner, "signatures")
        if not store.hexists(key, signature_id):
            raise HTTPException(status_code=404, detail="Signature not found")
        if payload.is_default:
            for item in decode_rows(store.hgetall(key)):
                if item["id"] == signature_id:
                    continue
                item["is_default"] = False
                row_id = str(item.pop("id"))
                store.hset(key, row_id, json.dumps(item, separators=(",", ":")))
        row = payload.model_dump()
        row["name"] = " ".join(payload.name.split())
        row["updated_at"] = datetime.now(timezone.utc).isoformat()
        return put(redis, owner, "signatures", signature_id, row)

    @router.delete("/compose-signatures/{signature_id}", status_code=204)
    def delete_signature(
        signature_id: str, token: Annotated[str | None, Cookie(alias=cookie)] = None
    ):
        remove(redis, mailbox_key(token), "signatures", signature_id)

    return (
        list_templates,
        create_template,
        update_template,
        delete_template,
        list_signatures,
        create_signature,
        update_signature,
        delete_signature,
    )
