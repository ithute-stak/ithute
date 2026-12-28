from uuid import UUID

from .models import Purchase, Settlement, Supplier


class Purchases:
    """Company-scoped supplier directory and immutable purchase documents."""

    def __init__(self, conn, company_id):
        self._conn = conn
        self._id = company_id

    def add_supplier(self, supplier: Supplier) -> UUID:
        return self._conn.execute(
            """INSERT INTO accounting.suppliers(company_id,code,name,email)
            VALUES (%s,%s,%s,%s) RETURNING id""",
            (self._id, supplier.code, supplier.name, supplier.email),
        ).fetchone()["id"]

    def suppliers(self):
        return self._conn.execute(
            "SELECT * FROM accounting.suppliers WHERE company_id=%s ORDER BY code",
            (self._id,),
        ).fetchall()

    def update_supplier(self, key: UUID, supplier: Supplier, *, active: bool):
        if type(active) is not bool:
            raise ValueError("Explicit supplier status required")
        row = self._conn.execute(
            """UPDATE accounting.suppliers SET name=%s,email=%s,active=%s
            WHERE company_id=%s AND id=%s AND code=%s RETURNING *""",
            (supplier.name, supplier.email, active, self._id, key, supplier.code),
        ).fetchone()
        if not row:
            raise LookupError("Supplier unavailable")
        return row

    def record(self, document: Purchase | Settlement) -> UUID:
        return self._conn.execute(
            "SELECT accounting.record_purchase(%s,%s::jsonb) AS id",
            (self._id, document.model_dump_json(exclude_none=True)),
        ).fetchone()["id"]

    def document(self, key: UUID):
        row = self._conn.execute(
            "SELECT * FROM accounting.purchases WHERE company_id=%s AND id=%s",
            (self._id, key),
        ).fetchone()
        if not row:
            raise LookupError("Document unavailable")
        return row

    def documents(self, supplier_id: UUID):
        return self._conn.execute(
            """SELECT id,reference,supplier_reference,kind,issued,deadline,gross_minor,tax_minor,currency,journal_id
            FROM accounting.purchases WHERE company_id=%s AND supplier_id=%s ORDER BY issued,sequence""",
            (self._id, supplier_id),
        ).fetchall()
