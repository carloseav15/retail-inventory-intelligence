"""Store-bound PostgreSQL version of the order agent's read-only tools."""

from datetime import date
from typing import ClassVar, Literal

from fastapi.encoders import jsonable_encoder
from psycopg import Connection
from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator

MAX_RECORDS = 20


class ToolError(Exception):
    """An invalid tool call that the assistant can correct."""


class ToolArguments(BaseModel):
    model_config = ConfigDict(extra="forbid", str_max_length=120)

    @field_validator("*", mode="before")
    @classmethod
    def blank_means_missing(cls, value):
        if isinstance(value, str):
            return value.strip() or None
        return value


class SearchOrders(ToolArguments):
    """Find orders by ID, customer, status or SKU. Status is at scenario end."""

    order_id: str | None = Field(None, description="Exact order ID, e.g. SO-1-0")
    customer: str | None = Field(None, description="Partial or full customer name")
    status: (
        Literal["processing", "shipped", "delivered", "delayed", "cancelled"] | None
    ) = None
    sku: str | None = None


class Catalog(ToolArguments):
    sku: str | None = Field(None, description="Exact SKU, e.g. CHR-100")
    product_name: str | None = Field(None, description="Partial or full product name")


class CheckInventory(Catalog):
    """Check recorded, reserved and physically verified units. Defaults to latest week."""

    week_of: date | None = Field(None, description="Exact Monday in YYYY-MM-DD format")


class Sessions(ToolArguments):
    week_of: date | None = None
    kind: Literal["full", "search"] | None = None


class Readings(Sessions):
    week_of: date
    sku: str | None = None


ORDERS = """
SELECT o.*, count(*) OVER () AS matches, (SELECT jsonb_agg(jsonb_build_object(
        'sku',l.sku,'product',p.name,'quantity',l.quantity) ORDER BY l.sku)
    FROM order_lines l JOIN products p USING (sku)
    WHERE l.order_id=o.order_id) AS items
FROM orders o
WHERE o.store_id=%(store)s
 AND (%(order_id)s::text IS NULL OR o.order_id=upper(%(order_id)s))
 AND (%(customer)s::text IS NULL OR strpos(lower(o.customer),lower(%(customer)s))>0)
 AND (%(status)s::text IS NULL OR o.status=%(status)s)
 AND (%(sku)s::text IS NULL OR EXISTS (
    SELECT FROM order_lines l WHERE l.order_id=o.order_id AND l.sku=upper(%(sku)s)))
ORDER BY o.ordered_on DESC, o.order_id
"""

PRODUCT_FILTER = """
 AND (%(sku)s::text IS NULL OR p.sku=upper(%(sku)s))
 AND (%(product_name)s::text IS NULL OR strpos(lower(p.name),lower(%(product_name)s))>0)
"""

CATALOG = (
    """
SELECT p.* FROM products p WHERE EXISTS (
    SELECT FROM inventory_snapshots i WHERE i.store_id=%(store)s AND i.sku=p.sku)
"""
    + PRODUCT_FILTER
    + " ORDER BY p.sku"
)

# Bound the page before aggregating RFID evidence, including for the annual dataset.
INVENTORY = (
    """
WITH page AS (
    SELECT i.*, p.name AS product, count(*) OVER () AS matches
    FROM inventory_snapshots i JOIN products p USING (sku)
    WHERE i.store_id=%(store)s AND i.week_of=coalesce(%(week_of)s::date,
        (SELECT max(week_of) FROM inventory_snapshots WHERE store_id=%(store)s))
"""
    + PRODUCT_FILTER
    + """
    ORDER BY i.sku LIMIT %(limit)s OFFSET %(offset)s
)
SELECT page.*, e.initial_units, e.verified_units, e.pending
FROM page LEFT JOIN LATERAL (
    SELECT initial_units, verified_units, pending FROM count_evidence c
    WHERE c.store_id=page.store_id AND c.week_of=page.week_of AND c.sku=page.sku
    OFFSET 0 -- Keep the aggregate correlated to each requested key.
) e ON true
ORDER BY page.sku
"""
)

SESSION_FILTER = """
WHERE store_id=%(store)s
 AND (%(week_of)s::date IS NULL OR week_of=%(week_of)s)
 AND (%(kind)s::text IS NULL OR kind=%(kind)s)
"""
SESSIONS = (
    "SELECT * FROM scan_sessions " + SESSION_FILTER + " ORDER BY week_of DESC, kind"
)
READINGS = (
    """
WITH page AS (
    SELECT * FROM rfid_readings
"""
    + SESSION_FILTER
    + """
    AND (%(sku)s::text IS NULL OR sku=upper(%(sku)s))
    ORDER BY kind,sku,unit_id LIMIT %(limit)s OFFSET %(offset)s
)
SELECT page.*, t.epc FROM page JOIN rfid_tags t USING(store_id,sku,unit_id)
ORDER BY kind,sku,unit_id
"""
)


class Toolbox:
    """A request owns its connection. Callers cannot select another store via filters."""

    tools: ClassVar = {"search_orders": SearchOrders, "check_inventory": CheckInventory}
    queries: ClassVar = {
        SearchOrders: ORDERS,
        CheckInventory: INVENTORY,
        Catalog: CATALOG,
        Sessions: SESSIONS,
        Readings: READINGS,
    }

    def __init__(self, conn: Connection, store_id: int):
        self.conn = conn
        self.store_id = store_id

    def definitions(self):
        return [
            {
                "type": "function",
                "function": {
                    "name": name,
                    "description": args.__doc__,
                    "parameters": args.model_json_schema(),
                },
            }
            for name, args in self.tools.items()
        ]

    def run(self, name: str, raw_arguments: str) -> dict:
        if name not in self.tools:
            raise ToolError("Unknown tool")
        try:
            filters = self.tools[name].model_validate_json(raw_arguments or "{}")
        except ValidationError as exc:
            raise ToolError(f"Invalid arguments for {name}") from exc
        return self.page(filters)

    def page(self, filters: ToolArguments, limit=MAX_RECORDS, offset=0):
        query = self.queries[type(filters)]
        if not isinstance(filters, (CheckInventory, Readings)):
            query += " LIMIT %(limit)s OFFSET %(offset)s"
        params = {
            **filters.model_dump(),
            "store": self.store_id,
            "limit": limit + 1,
            "offset": offset,
        }
        rows = self.conn.execute(query, params).fetchall()
        result = {"truncated": len(rows) > limit, "records": rows[:limit]}
        if isinstance(filters, (SearchOrders, CheckInventory)) and offset == 0:
            result["total_matches"] = rows[0]["matches"] if rows else 0
        for record in result["records"]:
            record.pop("matches", None)
        return jsonable_encoder(result)
