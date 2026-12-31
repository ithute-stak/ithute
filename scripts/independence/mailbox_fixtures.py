"""Projection schemas for disposable iMail and Office tests only."""

AUTHORITY_SCHEMA = """
    CREATE TABLE tenants(id uuid PRIMARY KEY, status text NOT NULL,
        approved_at timestamptz, rejected_at timestamptz);
    CREATE TABLE users(id uuid PRIMARY KEY, is_active boolean NOT NULL,
        created_at timestamptz NOT NULL);
    CREATE TABLE tenant_memberships(id uuid PRIMARY KEY,
        tenant_id uuid NOT NULL REFERENCES tenants(id), user_id uuid NOT NULL REFERENCES users(id),
        role text NOT NULL, status text NOT NULL, created_at timestamptz NOT NULL,
        UNIQUE (tenant_id,user_id));
    CREATE TABLE domains(id uuid PRIMARY KEY, tenant_id uuid NOT NULL REFERENCES tenants(id),
        created_by_user_id uuid NOT NULL REFERENCES users(id), ascii_name text NOT NULL UNIQUE,
        status text NOT NULL, mail_enabled boolean NOT NULL, created_at timestamptz NOT NULL,
        ownership_verified_at timestamptz);
    CREATE TABLE mailboxes(id uuid PRIMARY KEY, tenant_id uuid NOT NULL REFERENCES tenants(id),
        domain_id uuid NOT NULL REFERENCES domains(id), created_by_user_id uuid NOT NULL REFERENCES users(id),
        address text NOT NULL UNIQUE, created_at timestamptz NOT NULL);
"""

DIRECTORY_SCHEMA = """
        CREATE TABLE mailboxes(
            id uuid PRIMARY KEY, tenant_id uuid NOT NULL, domain_id uuid NOT NULL,
            created_by_user_id uuid NOT NULL, local_part varchar(64) NOT NULL,
            address varchar(320) NOT NULL UNIQUE, status text NOT NULL,
            storage_type text NOT NULL, UNIQUE(domain_id,local_part))
"""

# Only these two event types are provided in the synthetic audit projection.
CREATION_SCHEMA = """
    CREATE TABLE audit_logs(
        id uuid PRIMARY KEY, tenant_id uuid, actor_user_id uuid,
        action varchar(100) NOT NULL, resource_type varchar(100) NOT NULL,
        resource_id varchar(100), metadata_json text, created_at timestamptz NOT NULL
    )
"""


def create_event(db, key, tenant, actor, resource, identifier, metadata, created):
    import json
    from sqlalchemy import text

    db.execute(
        text("""INSERT INTO audit_logs VALUES
             (:key,:tenant,:actor,:action,:kind,:identifier,:metadata,:created)"""),
        dict(
            key=key,
            tenant=tenant,
            actor=actor,
            action=resource + ".create",
            kind=resource,
            identifier=str(identifier),
            metadata=json.dumps(metadata, sort_keys=True),
            created=created,
        ),
    )
