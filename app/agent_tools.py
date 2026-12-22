"""Reuse store-bound queries from the API. Tools accept filters, never SQL or a store."""

from datetime import date
from typing import ClassVar

from fastapi.encoders import jsonable_encoder
from pydantic import Field, ValidationError

from . import reconciliation as recon
from .tools import CheckInventory, SearchOrders, ToolArguments, Toolbox, ToolError


class Weekly(recon.Cut):
    """Weekly totals for shortages, surplus, recoveries and transitions. No SKU filter."""


class History(ToolArguments):
    """Weekly counts of one SKU through the optional cutoff, newest first."""

    sku: str = Field(min_length=1)
    week_of: date | None = None


class Differences(recon.Filters):
    """List discrepancies by direction, transition, action and minimum consecutive weeks."""


class Queue(recon.Cut):
    """Prioritized physical search list for a given week, or latest."""


class Scans(recon.Cut):
    """RFID session identifiers, tag totals and read counts for one week, or latest."""


SESSIONS = """
SELECT s.store_id, s.week_of, s.kind, i.session_id, i.total_reads,
       coalesce(i.unique_tags,(SELECT count(*) FROM rfid_readings r
          WHERE (r.store_id,r.week_of,r.kind)=(s.store_id,s.week_of,s.kind))) AS unique_tags
FROM scan_sessions s LEFT JOIN rfid_imports i USING(store_id,week_of,kind)
WHERE s.store_id=%(store)s AND s.week_of=ANY(%(weeks)s)
ORDER BY s.week_of DESC,s.kind
"""


class AssistantTools(Toolbox):
    tools: ClassVar = {
        **Toolbox.tools,
        "weekly_summary": Weekly,
        "sku_history": History,
        "list_discrepancies": Differences,
        "search_queue": Queue,
        "rfid_sessions": Scans,
    }

    def sessions(self, weeks):
        if not weeks:
            return []
        return recon.rows(self, SESSIONS, weeks=weeks)

    def lookup(self, name, raw):
        try:
            args = self.tools[name].model_validate_json(raw)
        except (KeyError, ValidationError) as exc:
            raise ToolError("Unknown tool or invalid filters") from exc
        if isinstance(args, (SearchOrders, CheckInventory)):
            return super().run(name, raw)
        params = args.model_dump()
        if isinstance(args, Scans):
            week = (
                args.week_of
                or self.conn.execute(
                    "SELECT max(week_of) AS cut FROM scan_sessions WHERE store_id=%s AND kind='full'",
                    (self.store_id,),
                ).fetchone()["cut"]
            )
            records = self.sessions([week]) if week else []
        else:
            query = {
                Weekly: recon.SUMMARY,
                History: recon.HISTORY,
                Differences: recon.DETAIL_ROWS,
                Queue: recon.QUEUE_ROWS,
            }[type(args)]
            if isinstance(args, Differences) and not any(
                (args.direction, args.transition, args.action, args.sku, args.min_weeks)
            ):
                params["min_weeks"] = 1
            if isinstance(args, (Queue, Differences)):
                query = (
                    "SELECT *, count(*) OVER () AS matching_rows " + query + " LIMIT 20"
                )
            records = recon.rows(self, query, **params)
        total = len(records)
        for row in records:
            total = row.pop("matching_rows", total)
        limit = 52 if isinstance(args, History) else 20
        return jsonable_encoder(
            {
                "records": records[:limit],
                "total_matches": total,
                "truncated": total > limit,
            }
        )

    def evidence(self, name, records):
        if name == "search_orders":
            return []
        if name == "rfid_sessions":
            return records
        weeks = sorted({date.fromisoformat(row["week_of"]) for row in records})
        return jsonable_encoder(self.sessions(weeks))
