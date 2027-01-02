from datetime import date
from uuid import UUID

from .models import Entry, Product, StockMove


class Inventory:
    def __init__(self, conn, company_id):
        self._conn = conn
        self._id = company_id

    def add_warehouse(self, entry: Entry) -> UUID:
        return self._conn.execute(
            "INSERT INTO accounting.warehouses(company_id,code,name) VALUES (%s,%s,%s) RETURNING id",
            (self._id, entry.code, entry.name),
        ).fetchone()["id"]

    def add_location(self, warehouse_id: UUID, entry: Entry) -> UUID:
        return self._conn.execute(
            "INSERT INTO accounting.locations(company_id,warehouse_id,code,name) VALUES (%s,%s,%s,%s) RETURNING id",
            (self._id, warehouse_id, entry.code, entry.name),
        ).fetchone()["id"]

    def add_product(self, p: Product) -> UUID:
        return self._conn.execute(
            """INSERT INTO accounting.products(company_id,code,name,kind,costing,stock_account,cogs_account,variance_account,reorder_level)
            VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s) RETURNING id""",
            (
                self._id,
                p.code,
                p.name,
                p.kind,
                p.costing,
                p.stock_account,
                p.cogs_account,
                p.variance_account,
                p.reorder_level,
            ),
        ).fetchone()["id"]

    def move(self, move: StockMove) -> UUID:
        return self._conn.execute(
            "SELECT accounting.move_stock(%s,%s) AS id",
            (self._id, move.model_dump_json(exclude_none=True)),
        ).fetchone()["id"]

    def locations(self):
        return self._conn.execute(
            """SELECT w.id AS warehouse_id,w.code AS warehouse,w.name AS warehouse_name,
            l.id AS location_id,l.code,l.name FROM accounting.warehouses w
            LEFT JOIN accounting.locations l ON l.company_id=w.company_id AND l.warehouse_id=w.id
            WHERE w.company_id=%s ORDER BY w.code,l.code""",
            (self._id,),
        ).fetchall()

    def catalog(self):
        return self._conn.execute(
            "SELECT * FROM accounting.products WHERE company_id=%s ORDER BY code",
            (self._id,),
        ).fetchall()

    def history(self, product_id: UUID):
        return self._conn.execute(
            "SELECT * FROM accounting.stock_moves WHERE company_id=%s AND product_id=%s ORDER BY sequence",
            (self._id, product_id),
        ).fetchall()

    def balances(self, as_of: date, *, low_only: bool = False):
        return self._conn.execute(
            """
        WITH moves AS (SELECT * FROM accounting.stock_moves WHERE company_id=%s AND day<=%s),
        legs AS (SELECT product_id,location_id,quantity,value_minor FROM moves
            UNION ALL SELECT product_id,destination_id,-quantity,-value_minor FROM moves WHERE destination_id IS NOT NULL)
        SELECT p.id AS product_id,p.code,l.warehouse_id,l.id AS location_id,l.code AS location,
            coalesce(sum(quantity),0)::bigint AS quantity,coalesce(sum(value_minor),0)::bigint AS value_minor,
            p.reorder_level FROM accounting.products p JOIN accounting.locations l USING(company_id)
            LEFT JOIN legs m ON m.product_id=p.id AND m.location_id=l.id
            WHERE p.company_id=%s AND p.kind='stock'
            GROUP BY p.company_id,p.id,l.company_id,l.id
            HAVING NOT %s OR coalesce(sum(quantity),0)<=p.reorder_level ORDER BY p.code,l.code,l.id
        """,
            (self._id, as_of, self._id, low_only),
        ).fetchall()
