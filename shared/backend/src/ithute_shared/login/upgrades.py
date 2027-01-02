"""Plan and apply additive product login extensions in an operator transaction.

This does not bootstrap a login schema, grant privileges, or change any business
table. The operator owns commit or rollback. Never called during app startup.
"""

from sqlalchemy import inspect, select

from .storage import deployment, metadata
from .lifecycle import tickets
from .logout_events import receipts
from .notices import notices, preferences
from .organisations import organisations
from ..security.storage import schema

extensions = {
    "account_tickets": tickets,
    "organisations": organisations,
    "notice_preferences": preferences,
    "notices": notices,
    "logout_receipts": receipts,
}


def _check_table(inspector, namespace, table):
    columns = inspector.get_columns(table.name, schema=namespace)
    if {col["name"] for col in columns} != set(table.c.keys()):
        raise ValueError(f"Column drift in {table.name}")
    for item in columns:
        expected = table.c[item["name"]]
        if item["nullable"] != expected.nullable or not isinstance(
            item["type"], type(expected.type)
        ):
            raise ValueError(f"Type or nullability drift in {table.name}")
    key = inspector.get_pk_constraint(table.name, schema=namespace)
    if key["constrained_columns"] != list(table.primary_key.columns.keys()):
        raise ValueError(f"Primary key drift in {table.name}")
    if table is tickets:
        unique = inspector.get_unique_constraints(table.name, schema=namespace)
        if not any(
            item["column_names"] == ["tenant", "purpose", "name"] for item in unique
        ):
            raise ValueError("Missing account ticket uniqueness constraint")


def plan(connection, product, requested):
    if (
        not isinstance(requested, (tuple, list))
        or not requested
        or any(item not in extensions for item in requested)
    ):
        raise ValueError("Explicit known extensions required")
    namespace = schema(connection)
    inspector = inspect(connection)
    names = set(inspector.get_table_names(schema=namespace))
    if not {table.name for table in metadata.tables.values()} <= names:
        raise ValueError("Missing product login baseline")
    if connection.execute(select(deployment.c.product)).scalar_one() != product:
        raise ValueError("Wrong product database")
    for name, table in extensions.items():
        if name in names:
            _check_table(inspector, namespace, table)
    return tuple(name for name in extensions if name in requested and name not in names)


def apply(connection, product, requested):
    if connection.dialect.name != "postgresql" or not connection.in_transaction():
        raise ValueError("An explicit PostgreSQL transaction is required")
    if connection.get_execution_options().get(
        "isolation_level"
    ) == "AUTOCOMMIT" or getattr(
        connection.connection.driver_connection, "autocommit", False
    ):
        raise ValueError("Autocommit is unsupported")
    owner = connection.execute(
        select(deployment.c.product).with_for_update()
    ).scalar_one()
    if owner != product:
        raise ValueError("Wrong product database")
    changes = plan(connection, product, requested)
    for name in changes:
        extensions[name].create(connection, checkfirst=False)
    if plan(connection, product, requested):
        raise ValueError("Upgrade verification failed")
    return changes
