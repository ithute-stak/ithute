"""Offline disabled-server or retired-equipment staging. No network or agent client."""

from dataclasses import asdict, dataclass
from datetime import datetime, timezone
import json
import re
from uuid import UUID, uuid5

from sqlalchemy import func, or_, select, text

from ithute_shared.login.organisations import organisations
from .source_contract import freeze_source, require_current_target, require_keys
from .target_contract import require_history_store, require_owner_store

# Only these fixed identifiers may enter the dependency queries. An allocation
# is a cost record, never evidence that the customer owns the equipment.
ALLOCATION = "tenant_infrastructure_allocations"
DEPENDENCIES = (
    ("infrastructure_commercial_profiles", "server_id"),
    ("hardware_telemetry_snapshots", "server_id"),
    ("hardware_maintenance_windows", "server_id"),
    ("hardware_alert_acknowledgements", "server_id"),
    ("hardware_incidents", "server_id"),
    ("hardware_maintenance_tasks", "server_id"),
    ("hardware_failure_labels", "server_id"),
    ("hardware_shadow_predictions", "server_id"),
    ("infrastructure_server_agents", "server_id"),
    ("infrastructure_telemetry_snapshots", "server_id"),
    ("infrastructure_wireguard_peers", "server_id"),
    ("infrastructure_network_grants", "source_server_id"),
    ("infrastructure_network_grants", "target_server_id"),
    ("infrastructure_network_observations", "source_server_id"),
    ("infrastructure_network_observations", "target_server_id"),
    ("infrastructure_agent_commands", "server_id"),
    ("infrastructure_container_snapshots", "server_id"),
    ("infrastructure_security_snapshots", "server_id"),
)


@dataclass(frozen=True, repr=False)
class RetirementV1:
    """Externally reviewed ownership and retirement, specific to one destination."""

    product: str
    review: UUID
    reviewer: UUID
    tenant: UUID
    company: str
    server: UUID
    allocation: UUID
    creator: UUID
    name: str
    hostname: str
    region: str
    roles: tuple[str, ...]
    thresholds: tuple[int, int, int, int]
    server_updated: datetime
    allocation_updated: datetime
    reviewed: datetime
    equipment: UUID | None = None
    tag: str | None = None

    def validate(self):
        ids = (
            self.review,
            self.reviewer,
            self.tenant,
            self.server,
            self.allocation,
            self.creator,
        )
        if self.product == "hardware":
            ids += (self.equipment,)
            if type(self.tag) is not str or not re.fullmatch(
                r"[A-Z0-9._-]{1,80}", self.tag
            ):
                raise ValueError("Reviewed equipment tag required")
        elif (
            self.product != "operations"
            or self.equipment is not None
            or self.tag is not None
        ):
            raise ValueError("Unexpected asset scope")
        if (
            any(type(x) is not UUID or not x.int for x in ids)
            or len(set(ids)) != len(ids)
            or any(
                type(x) is not datetime or x.utcoffset() is None
                for x in (self.reviewed, self.server_updated, self.allocation_updated)
            )
            or max(self.server_updated, self.allocation_updated) > self.reviewed
        ):
            raise ValueError("Separate owner, review and valid timestamps required")
        for label, minimum, maximum in (
            (self.company, 1, 150),
            (self.name, 2, 120),
            (self.region, 2, 80),
        ):
            if (
                type(label) is not str
                or not minimum <= len(label) <= maximum
                or label.strip() != label
                or not label.isprintable()
            ):
                raise ValueError("Invalid asset label")
        if (
            type(self.hostname) is not str
            or len(self.hostname) > 253
            or any(
                not re.fullmatch(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?", part)
                for part in self.hostname.split(".")
            )
            or type(self.roles) is not tuple
            or not self.roles
            or any(type(role) is not str for role in self.roles)
            or tuple(sorted(set(self.roles))) != self.roles
            or not set(self.roles)
            <= {"application", "database", "storage", "build", "backup"}
            or type(self.thresholds) is not tuple
            or len(self.thresholds) != 4
            or any(
                type(x) is not int or not 50 <= x <= 100 for x in self.thresholds[:3]
            )
            or type(self.thresholds[3]) is not int
            or not 2 <= self.thresholds[3] <= 1440
        ):
            raise ValueError("Unexpected server configuration")


def _dependencies(db, server):
    expected = ((ALLOCATION, "server_id"), *DEPENDENCIES)
    children = sorted({table for table, _ in expected})
    names = ", ".join("ONLY public." + name for name in children)
    db.execute(text(f"LOCK TABLE {names} IN ACCESS SHARE MODE NOWAIT"))
    actual = db.execute(text("""
        SELECT c.relname,a.attname FROM pg_catalog.pg_constraint f
        JOIN pg_catalog.pg_class c ON c.oid=f.conrelid
        JOIN pg_catalog.pg_attribute a ON a.attrelid=c.oid AND a.attnum=f.conkey[1]
        JOIN pg_catalog.pg_attribute p ON p.attrelid=f.confrelid AND p.attnum=f.confkey[1]
        WHERE f.contype='f' AND f.confrelid='public.infrastructure_servers'::regclass
          AND c.relnamespace='public'::regnamespace AND cardinality(f.conkey)=1
          AND f.convalidated AND NOT f.condeferrable AND f.confdeltype='c' AND p.attname='id'
          AND c.relkind='r' AND NOT c.relispartition AND NOT c.relrowsecurity AND NOT c.relhasrules
          AND NOT EXISTS(SELECT FROM pg_catalog.pg_inherits WHERE inhparent=c.oid OR inhrelid=c.oid)
    """)).all()
    total = db.scalar(text("""
        SELECT count(*) FROM pg_catalog.pg_constraint WHERE contype='f'
          AND confrelid='public.infrastructure_servers'::regclass
    """))
    if total != len(expected) or sorted(map(tuple, actual)) != sorted(expected):
        raise ValueError("Unmapped or filtered server link")
    checks = " OR ".join(
        f"EXISTS(SELECT FROM public.{table} WHERE {column}=:server)"
        for table, column in DEPENDENCIES
    )
    if db.scalar(text("SELECT " + checks), dict(server=server)):
        raise ValueError("Linked server history requires separate review")


def snapshot(source, approved):
    if type(approved) is not RetirementV1:
        raise ValueError("Reviewed retirement required")
    approved.validate()
    with source.begin() as db:
        freeze_source(db)
        return _reviewed_row(db, approved)


def _reviewed_row(db, approved):
    db.execute(text("""LOCK TABLE ONLY public.infrastructure_servers,
        ONLY public.tenants, ONLY public.users IN ACCESS SHARE MODE NOWAIT"""))
    _dependencies(db, approved.server)
    require_keys(
        db,
        ("tenants", "users", "infrastructure_servers", ALLOCATION),
        {
            (ALLOCATION, ("tenant_id", "server_id")),
            ("infrastructure_servers", ("hostname",)),
        },
        {
            (ALLOCATION, "tenant_id", "tenants"),
            (ALLOCATION, "server_id", "infrastructure_servers"),
            (ALLOCATION, "created_by_user_id", "users"),
            (ALLOCATION, "updated_by_user_id", "users"),
            ("infrastructure_servers", "created_by_user_id", "users"),
        },
    )
    row = db.execute(
        text("""
        SELECT t.name AS company,s.name,s.hostname,s.region,s.roles_json,
            s.cpu_alert_percent,s.memory_alert_percent,s.disk_alert_percent,s.offline_alert_minutes,
            s.updated_at,a.updated_at
        FROM public.infrastructure_servers s
        JOIN public.tenant_infrastructure_allocations a ON a.server_id=s.id
        JOIN public.tenants t ON t.id=a.tenant_id
        JOIN public.users u ON u.id=s.created_by_user_id
        WHERE s.id=:server AND t.id=:tenant AND a.id=:allocation AND u.id=:creator
            AND u.is_active AND u.created_at<=s.created_at AND s.created_at<=s.updated_at
            AND t.status::text='active' AND t.approved_at<=a.created_at AND t.rejected_at IS NULL
            AND s.created_at<=a.created_at AND a.created_at<=a.updated_at
            AND s.mail_node_id IS NULL AND s.hosting_node_id IS NULL
            AND s.status='disabled' AND s.public_ip IS NULL AND s.provider IS NULL AND s.notes IS NULL
            AND a.active IS FALSE AND a.source='manual' AND a.notes IS NULL
            AND a.created_by_user_id=u.id AND a.updated_by_user_id=u.id
            AND NOT EXISTS (SELECT FROM public.tenant_infrastructure_allocations x
                            WHERE x.server_id=s.id AND x.id<>a.id)
            AND NOT EXISTS (SELECT FROM public.infrastructure_servers other
                            WHERE other.id<>s.id AND lower(rtrim(btrim(other.hostname),'.'))=s.hostname)
    """),
        dict(
            server=approved.server,
            tenant=approved.tenant,
            allocation=approved.allocation,
            creator=approved.creator,
        ),
    ).all()
    if len(row) != 1:
        raise ValueError("Missing or ambiguous disabled inventory")
    fields = tuple(row[0])
    if (
        fields[:4]
        != (approved.company, approved.name, approved.hostname, approved.region)
        or json.loads(fields[4]) != list(approved.roles)
        or fields[5:9] != approved.thresholds
        or fields[9:] != (approved.server_updated, approved.allocation_updated)
    ):
        raise ValueError("Inventory changed after review")
    return approved


def _event_id(unit, operator):
    """Stable replay key for the projection, never proof of reviewer identity."""
    fields = asdict(unit)
    for key, value in fields.items():
        if type(value) is datetime:
            fields[key] = value.astimezone(timezone.utc).isoformat(
                timespec="microseconds"
            )
    fields["operator"] = operator
    return uuid5(
        unit.review, "asset.v1:" + json.dumps(fields, sort_keys=True, default=str)
    )


def stage(db, source, approved, *, apply=False, operator=None):
    """Resnapshot before every match. A source export must remain offline and frozen."""
    require_current_target(db)
    if type(apply) is not bool or type(approved) is not RetirementV1:
        raise ValueError("Explicit retirement approval required")
    approved.validate()
    if apply and (
        type(operator) is not UUID
        or not operator.int
        or operator in (approved.creator, approved.reviewer)
    ):
        raise ValueError("Separate operator required")
    unit = snapshot(source, approved)
    return _stage_unit(db, unit, apply, operator)


def _stage_unit(db, unit, apply, operator, *, inventory=None):
    tenant = str(unit.tenant)
    if unit.product == "hardware":
        from ithute_hardware import storage as m

        table = m.Equipment.__table__
        key = unit.equipment
        fk = "equipment_id"
        values = dict(
            id=key,
            tenant_id=unit.tenant,
            tag=unit.tag,
            name=unit.name,
            server_id=unit.server,
            retired=True,
            maintenance_until=None,
            last_seen=None,
        )
        duplicate = or_(
            table.c.server_id == unit.server,
            (table.c.tenant_id == unit.tenant)
            & (func.upper(func.btrim(table.c.tag)) == unit.tag),
        )
        related = (m.Reading, m.Incident)
    else:
        from ithute_operations import storage as m

        table = m.Server.__table__
        key = unit.server
        fk = "server_id"
        cpu, memory, disk, offline = unit.thresholds
        values = dict(
            id=key,
            tenant_id=unit.tenant,
            name=unit.name,
            hostname=unit.hostname,
            public_ip=None,
            provider=None,
            region=unit.region,
            roles_json=json.dumps(unit.roles),
            notes=None,
            status="disabled",
            cpu_alert_percent=cpu,
            memory_alert_percent=memory,
            disk_alert_percent=disk,
            offline_alert_minutes=offline,
        )
        duplicate = (
            func.lower(func.rtrim(func.btrim(table.c.hostname), ".")) == unit.hostname
        )
        related = (m.Sample, m.Incident, m.Review)
    audit = m.Audit.__table__
    version = "v1" if inventory is None else "v2"
    action = "seed." + unit.product + ".retired." + version

    def event_id(actor):
        single = _event_id(unit, actor)
        if inventory is None:
            return single
        return uuid5(single, inventory)

    with db.begin_nested():
        require_owner_store(db, unit.product, m.Account.__table__, apply=apply)
        require_history_store(
            db, table, audit, *(t.__table__ for t in related), apply=apply
        )
        if db.execute(
            select(organisations.c.name, organisations.c.active).where(
                organisations.c.tenant == tenant
            )
        ).all() != [(unit.company, False)] or db.execute(
            select(m.Account.tenant_id).where(m.Account.tenant_id == unit.tenant)
        ).all() != [
            (unit.tenant,)
        ]:
            raise ValueError(
                "Inactive matching organisation and product account required"
            )

        def matches():
            records = (
                db.execute(select(table).where(or_(table.c.id == key, duplicate)))
                .mappings()
                .all()
            )
            events = (
                db.execute(
                    select(audit).where(
                        or_(audit.c[fk] == key, audit.c.reference == unit.review)
                    )
                )
                .mappings()
                .all()
            )
            for model in related:
                if db.execute(
                    select(model.__table__.c[fk])
                    .where(model.__table__.c[fk] == key)
                    .limit(1)
                ).first():
                    raise ValueError("Destination history already exists")
            if not records and not events:
                return False
            if (
                records != [values]
                or len(events) != 1
                or events[0][fk] != key
                or events[0]["action"] != action
                or events[0]["reference"] != unit.review
                or events[0]["actor"] in (unit.creator, unit.reviewer)
                or not events[0]["actor"].int
                or ((apply or inventory is not None) and events[0]["actor"] != operator)
                or events[0]["id"] != event_id(events[0]["actor"])
            ):
                raise ValueError("Conflicting inventory or approval record")
            return True

        found = matches()
        if apply and not found:
            db.execute(table.insert().values(**values))
            db.execute(
                audit.insert().values(
                    **{fk: key},
                    id=event_id(operator),
                    actor=operator,
                    action=action,
                    reference=unit.review,
                )
            )
            if not matches():
                raise ValueError("Incomplete inventory")
    return dict(source=1, matching=int(found), inserted=int(apply and not found))


@dataclass(frozen=True, repr=False)
class RetiredInventoryV2:
    """A complete reviewed allocation set for one tenant in one product."""

    units: tuple[RetirementV1, ...]
    operator: UUID

    def ordered(self):
        if type(self.units) is not tuple or not self.units:
            raise ValueError("Nonempty retirement inventory required")
        if type(self.operator) is not UUID or not self.operator.int:
            raise ValueError("Reviewed operator required")
        for unit in self.units:
            if type(unit) is not RetirementV1:
                raise ValueError("Individual asset review required")
            unit.validate()
        first = self.units[0]
        if any(
            (unit.tenant, unit.company, unit.product)
            != (first.tenant, first.company, first.product)
            for unit in self.units
        ):
            raise ValueError("Mixed inventory scope")
        creators = {unit.creator for unit in self.units}
        reviewers = {unit.reviewer for unit in self.units}
        identities = {first.tenant, self.operator} | creators | reviewers
        if len(identities) != 2 + len(creators) + len(reviewers):
            raise ValueError("Separate inventory actors required")
        hosts, tags = set(), set()
        for unit in self.units:
            for value in (unit.server, unit.allocation, unit.review, unit.equipment):
                if value is not None:
                    if value in identities:
                        raise ValueError("Repeated inventory identity")
                    identities.add(value)
            if unit.hostname in hosts or (unit.tag is not None and unit.tag in tags):
                raise ValueError("Repeated inventory label")
            hosts.add(unit.hostname)
            tags.add(unit.tag)
        return tuple(sorted(self.units, key=lambda unit: unit.server))


def stage_inventory(db, source, approved, *, apply=False, operator=None):
    """Insert the whole retired set or verify an exact replay. Caller owns commit."""
    require_current_target(db)
    if type(approved) is not RetiredInventoryV2 or type(apply) is not bool:
        raise ValueError("Explicit v2 inventory required")
    units = approved.ordered()
    if (apply and (type(operator) is not UUID or operator != approved.operator)) or (
        not apply and operator is not None
    ):
        raise ValueError("Unexpected inventory operator")
    first = units[0]
    with source.begin() as view:
        freeze_source(view)
        for unit in units:
            _reviewed_row(view, unit)
        # Do not filter by state or creator. Even one unreviewed allocation
        # (including an active one) makes this closed inventory incomplete.
        actual = view.execute(
            text("""
            SELECT id,server_id FROM public.tenant_infrastructure_allocations
            WHERE tenant_id=:tenant ORDER BY server_id,id
        """),
            dict(tenant=first.tenant),
        ).all()
        if actual != [(unit.allocation, unit.server) for unit in units]:
            raise ValueError("Unreconciled source inventory")
    if first.product == "hardware":
        from ithute_hardware import storage as m

        table = m.Equipment.__table__
    else:
        from ithute_operations import storage as m

        table = m.Server.__table__

    # Bind each receipt to the entire ordered manifest once, in linear space.
    members = ",".join(str(_event_id(unit, approved.operator)) for unit in units)
    binding = "asset.v2:" + str(uuid5(approved.operator, "inventory.v2:" + members))
    with db.begin_nested():
        # Acquire the same locks in the same order as single-item staging.
        # A failed later unit must roll back earlier inserts and audit rows.
        counts = [
            _stage_unit(db, unit, apply, approved.operator, inventory=binding)
            for unit in units
        ]
        matched = sum(result["matching"] for result in counts)
        inserted = sum(result["inserted"] for result in counts)
        if matched not in (0, len(units)):
            raise ValueError("Partial retirement history")
        keys = {unit.equipment or unit.server for unit in units}
        current = set(
            db.scalars(select(table.c.id).where(table.c.tenant_id == first.tenant))
        )
        if current != (keys if matched or apply else set()):
            raise ValueError("Unexpected target inventory")
    return dict(source=len(units), matching=matched, inserted=inserted)
