"""Read-only integration ports. The adapter authenticates agents before returning evidence."""

from dataclasses import dataclass
import json
import re
from time import time
from typing import Callable
from uuid import UUID
from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import sessionmaker
from . import diagnostics as diag, storage as m
from .hardware_prediction import predict_hardware_drift


@dataclass(frozen=True)
class Binding:
    tenant_id: UUID
    server_id: UUID
    name: str


@dataclass(frozen=True)
class VerifiedReading:
    tenant_id: UUID
    server_id: UUID
    agent_id: str
    nonce: str
    issued: int
    payload: dict


@dataclass(frozen=True)
class Hardware:
    sessions: sessionmaker
    lookup: Callable[[UUID, UUID], Binding | None]
    observe: Callable[[UUID, UUID], VerifiedReading | None]

    def binding(self, tenant, server):
        try:
            row = self.lookup(tenant, server)
        except OSError:
            raise HTTPException(503, "Equipment directory unavailable") from None
        if (
            not isinstance(row, Binding)
            or (row.tenant_id, row.server_id) != (tenant, server)
            or not isinstance(row.name, str)
            or not row.name.strip()
            or len(row.name) > 255
        ):
            raise HTTPException(404, "Equipment source unavailable")
        return row

    def verify_equipment(self, row):
        """Only accept the same directory binding the owner registered."""
        if self.binding(row.tenant_id, row.server_id).name != row.name:
            raise HTTPException(409, "Equipment directory changed")

    def collect(self, db, row):
        self.verify_equipment(row)
        try:
            value = self.observe(row.tenant_id, row.server_id)
        except OSError:
            raise HTTPException(503, "Equipment observation unavailable") from None
        if not isinstance(value, VerifiedReading) or (
            value.tenant_id,
            value.server_id,
            value.agent_id,
        ) != (row.tenant_id, row.server_id, str(row.server_id)):
            raise HTTPException(403, "Unverified equipment source")
        # The observation adapter can take time. A reassignment during the
        # call must not attach an otherwise valid reading to the old asset.
        self.verify_equipment(row)
        now = int(time())
        if (
            type(value.issued) is not int
            or abs(value.issued - now) > 300
            or (row.last_seen is not None and value.issued <= row.last_seen)
        ):
            raise HTTPException(409, "Reading outside collection window")
        if not isinstance(value.nonce, str) or not re.fullmatch(
            "[0-9a-f]{32}", value.nonce
        ):
            raise HTTPException(422, "Invalid reading nonce")
        if db.scalar(
            select(m.Reading.id).filter_by(equipment_id=row.id, nonce=value.nonce)
        ):
            raise HTTPException(409, "Replayed reading")
        try:
            raw = json.dumps(value.payload, allow_nan=False)
            if len(raw) > 1048576 or "\\u0000" in raw:
                raise ValueError
            payload = json.loads(raw)
            if (
                type(payload) is not dict
                or type(payload.get("schema_version")) is not int
            ):
                raise ValueError
            diag._validate_payload(payload)
            health = diag._health(payload)
            history = []
            previous = None
            readings = db.scalars(
                select(m.Reading)
                .filter_by(equipment_id=row.id)
                .order_by(m.Reading.issued.desc())
                .limit(97)
            ).all()
            for sample in reversed(readings):
                history.append(
                    diag._prediction_point_from_health(
                        sample.health, previous, sample.payload
                    )
                )
                previous = sample.payload
            prediction = predict_hardware_drift(
                history[-96:],
                diag._prediction_point_from_health(health, previous, payload),
            )
            json.dumps([health, prediction], allow_nan=False)
        except (ValueError, TypeError, OverflowError, AttributeError, RecursionError):
            raise HTTPException(422, "Invalid hardware reading") from None
        sample = m.Reading(
            equipment_id=row.id,
            nonce=value.nonce,
            issued=value.issued,
            payload=payload,
            health=health,
            prediction=prediction,
        )
        db.add(sample)
        row.last_seen = value.issued
        incident = open_incident(db, row)
        if diag.active_risk(health, prediction["state"]):
            severity, _, summary = diag._hardware_incident_summary(
                row, health, prediction
            )
            if incident is None:
                incident = m.Incident(equipment_id=row.id, opened=value.issued)
                db.add(incident)
            elif severity != incident.severity:
                incident.acknowledged_by = None
            incident.severity = severity
            incident.summary = summary
            incident.suppressed = (row.maintenance_until or 0) > now
        elif incident:
            incident.resolved = value.issued
        db.flush()
        return sample


def open_incident(db, row):
    return db.scalars(
        select(m.Incident).filter_by(equipment_id=row.id, resolved=None)
    ).one_or_none()
