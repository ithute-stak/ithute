from uuid import UUID

from .models import Customer, Sale, Settlement


class Sales:
    """Company-scoped customer directory and immutable sales documents."""

    def __init__(self, conn, company_id):
        self._conn = conn
        self._id = company_id

    def add_customer(self, customer: Customer) -> UUID:
        return self._conn.execute(
            """INSERT INTO accounting.customers(company_id,code,name,email)
            VALUES (%s,%s,%s,%s) RETURNING id""",
            (self._id, customer.code, customer.name, customer.email),
        ).fetchone()["id"]

    def customers(self):
        return self._conn.execute(
            "SELECT * FROM accounting.customers WHERE company_id=%s ORDER BY code",
            (self._id,),
        ).fetchall()

    def update_customer(self, key: UUID, customer: Customer, *, active: bool):
        if type(active) is not bool:
            raise ValueError("Explicit customer status required")
        row = self._conn.execute(
            """UPDATE accounting.customers SET name=%s,email=%s,active=%s
            WHERE company_id=%s AND id=%s AND code=%s RETURNING *""",
            (customer.name, customer.email, active, self._id, key, customer.code),
        ).fetchone()
        if not row:
            raise LookupError("Customer unavailable")
        return row

    def record(self, document: Sale | Settlement) -> UUID:
        return self._conn.execute(
            "SELECT accounting.record_sale(%s,%s::jsonb) AS id",
            (self._id, document.model_dump_json(exclude_none=True)),
        ).fetchone()["id"]

    def document(self, key: UUID):
        row = self._conn.execute(
            "SELECT * FROM accounting.sales WHERE company_id=%s AND id=%s",
            (self._id, key),
        ).fetchone()
        if not row:
            raise LookupError("Document unavailable")
        return row

    def documents(self, customer_id: UUID):
        return self._conn.execute(
            """SELECT id,reference,kind,issued,deadline,gross_minor,tax_minor,currency,journal_id
            FROM accounting.sales WHERE company_id=%s AND customer_id=%s ORDER BY issued,sequence""",
            (self._id, customer_id),
        ).fetchall()
