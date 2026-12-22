"""Read-only weekly evidence, triage and localized CSV worklists."""

import csv
import io
from datetime import date
from typing import Literal

from fastapi import Response
from pydantic import Field

from .tools import ToolArguments, Toolbox


class Cut(ToolArguments):
    week_of: date | None = None


class Filters(Cut):
    sku: str | None = None
    direction: Literal["short", "over", "balanced"] | None = None
    transition: (
        Literal["baseline", "new", "repeated", "reversed", "resolved", "balanced"]
        | None
    ) = None
    action: Literal["search", "review_record", "verify_surplus", "none"] | None = None
    min_weeks: int = Field(0, ge=0)


class Export(Cut):
    language: Literal["en", "es"] = "en"


CUT = """
FROM reconciliation
WHERE store_id=%(store)s AND week_of=coalesce(%(week_of)s::date,
    (SELECT max(week_of) FROM weekly_evidence WHERE store_id=%(store)s))
"""
RANK = " ORDER BY priority NULLS LAST, variance_value DESC, consecutive_weeks DESC, sku"
DETAIL_ROWS = (
    CUT
    + """
 AND (%(sku)s::text IS NULL OR sku=upper(%(sku)s))
 AND (%(direction)s::text IS NULL OR direction=%(direction)s)
 AND (%(transition)s::text IS NULL OR transition=%(transition)s)
 AND (%(action)s::text IS NULL OR action=%(action)s)
 AND consecutive_weeks >= %(min_weeks)s
"""
    + RANK
)

DETAILS = "SELECT * " + DETAIL_ROWS
SUMMARY = (
    """
SELECT store_id, week_of, count(*) AS products,
       sum(greatest(pending,0)) AS short_units,
       sum(greatest(-pending,0)) AS over_units,
       sum(abs(pending)) AS gross_units,
       sum(greatest(pending,0)*unit_price) AS short_value,
       sum(greatest(-pending,0)*unit_price) AS over_value,
       sum(variance_value) AS gross_value,
       sum(recovered_units) AS recovered_units,
       count(*) FILTER (WHERE transition='baseline') AS baseline_lines,
       count(*) FILTER (WHERE transition='new') AS new_lines,
       count(*) FILTER (WHERE transition='repeated') AS repeated_lines,
       count(*) FILTER (WHERE transition='reversed') AS reversed_lines,
       count(*) FILTER (WHERE transition='resolved') AS resolved_lines,
       count(*) FILTER (WHERE resolution_evidence='book_changed') AS book_change_lines,
       count(*) FILTER (WHERE action='search') AS search_lines,
       count(*) FILTER (WHERE action='review_record') AS record_review_lines,
       count(*) FILTER (WHERE action='verify_surplus') AS surplus_review_lines
"""
    + CUT
    + " GROUP BY store_id,week_of"
)

QUEUE_ROWS = CUT + " AND action='search'" + RANK
QUEUE = "SELECT * " + QUEUE_ROWS
HISTORY = """
SELECT * FROM reconciliation WHERE store_id=%(store)s AND sku=upper(%(sku)s)
AND (%(week_of)s::date IS NULL OR week_of <= %(week_of)s)
ORDER BY week_of DESC
"""


def rows(tools: Toolbox, query: str, **params):
    return tools.conn.execute(query, {"store": tools.store_id, **params}).fetchall()


def listing(tools, query, filters, limit, offset):
    records = rows(
        tools,
        query + " LIMIT %(limit)s OFFSET %(offset)s",
        **filters,
        limit=limit + 1,
        offset=offset,
    )
    more = len(records) > limit
    return {
        "records": records[:limit],
        "truncated": more,
        "next_offset": offset + limit if more else None,
    }


def worklist(tools: Toolbox, params: Export):
    entries = rows(tools, QUEUE, week_of=params.week_of)
    out = io.StringIO()
    writer = csv.writer(out)
    writer.writerow(
        [
            "Store",
            "Week",
            "SKU",
            "Priority",
            "Expected",
            "Verified",
            "Missing",
            "Weeks",
            "Value (USD)",
        ]
        if params.language == "en"
        else [
            "Tienda",
            "Semana",
            "SKU",
            "Prioridad",
            "Esperadas",
            "Verificadas",
            "Faltantes",
            "Semanas",
            "Valor (USD)",
        ]
    )
    for row in entries:
        writer.writerow(
            [
                row["store_id"],
                row["week_of"],
                row["sku"],
                row["priority"],
                row["on_hand"],
                row["verified_units"],
                row["pending"],
                row["consecutive_weeks"],
                row["variance_value"],
            ]
        )
    filename = (
        f"search-{tools.store_id}-{params.week_of or 'latest'}-{params.language}.csv"
    )
    return Response(
        out.getvalue(),
        media_type="text/csv",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


# Aggregate the same transitions as the weekly scorecard, only over visible cuts.
TREND = """
WITH cuts AS (
    SELECT week_of FROM scan_sessions
    WHERE store_id=%(store)s AND kind='full' AND week_of<=%(week)s
    ORDER BY week_of DESC LIMIT 12
)
SELECT week_of, sum(greatest(pending,0)) AS short_units,
       sum(greatest(-pending,0)) AS over_units, sum(variance_value) AS gross_value,
       count(*) FILTER (WHERE transition='new') AS new_lines,
       count(*) FILTER (WHERE transition='resolved') AS resolved_lines
FROM reconciliation JOIN cuts USING(week_of)
WHERE store_id=%(store)s
GROUP BY week_of ORDER BY week_of
"""
