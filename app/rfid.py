"""Synthetic RFID session contract. No reader SDK or workplace file dependencies."""

import csv
import io
import re
from dataclasses import dataclass
from datetime import date

from inventory import prepare_history

HEADER = [
    "session_id",
    "store_id",
    "week_of",
    "kind",
    "sku",
    "epc",
    "read_count",
    "peak_rssi",
]
MAX_BYTES = 8 * 1024 * 1024


class InvalidBatch(ValueError):
    """Reject the entire file without echoing its contents."""


class Conflict(InvalidBatch):
    """The file conflicts with an existing session."""


@dataclass
class Batch:
    session_id: str
    store_id: int
    week: date
    kind: str
    tags: dict[str, tuple[str, int, int]]
    zeros: set[str]
    duplicates: int = 0

    @property
    def key(self):
        return self.store_id, self.week, self.kind


def parse_csv(data: bytes, store_id: int) -> Batch:
    if len(data) > MAX_BYTES:
        raise InvalidBatch("File exceeds 8 MiB")
    batch = None
    seen_skus = set()
    line = 1
    try:
        reader = csv.reader(
            io.StringIO(data.decode("utf-8-sig"), newline=""), strict=True
        )
        if next(reader, None) != HEADER:
            raise InvalidBatch("Expected the synthetic RFID header")
        for line, row in enumerate(reader, 2):
            if len(row) != len(HEADER):
                raise InvalidBatch(f"Row {line}: unexpected column count")
            session, store, week, kind, sku, epc, hits, rssi = row
            if (
                store != str(store_id)
                or kind not in ("full", "search")
                or not re.fullmatch(r"DEMO-[A-Z0-9-]{1,60}", session)
            ):
                raise InvalidBatch(f"Row {line}: invalid store, kind or demo session")
            if batch is None:
                try:
                    cut = date.fromisoformat(week)
                except ValueError:
                    raise InvalidBatch(f"Row {line}: invalid date") from None
                batch = Batch(session, store_id, cut, kind, {}, set())
            if (session, week, kind) != (
                batch.session_id,
                batch.week.isoformat(),
                batch.kind,
            ):
                raise InvalidBatch(f"Row {line}: mixed sessions or invalid ISO date")
            if not re.fullmatch(r"[A-Z0-9-]{1,40}", sku):
                raise InvalidBatch(f"Row {line}: invalid SKU")
            if (
                not epc
                and hits == "0"
                and not rssi
                and kind == "full"
                and sku not in seen_skus
            ):
                batch.zeros.add(sku)
                continue
            if sku in batch.zeros or not re.fullmatch(r"DEMO-[A-Z0-9-]{1,64}", epc):
                raise InvalidBatch(
                    f"Row {line}: invalid EPC or conflicting zero declaration"
                )
            if (
                not re.fullmatch(r"[1-9][0-9]{0,8}", hits)
                or not re.fullmatch(r"-?[0-9]{1,3}", rssi)
                or not -127 <= int(rssi) <= 0
            ):
                raise InvalidBatch(f"Row {line}: invalid read count or signal")
            item = (sku, int(hits), int(rssi))
            if epc in batch.tags:
                if batch.tags[epc] != item:
                    raise InvalidBatch(
                        f"Row {line}: conflicting observations for one EPC"
                    )
                batch.duplicates += 1
            batch.tags[epc] = item
            seen_skus.add(sku)
    except (UnicodeError, csv.Error):
        raise InvalidBatch(f"Malformed UTF-8 CSV near row {line}") from None
    if batch is None:
        raise InvalidBatch("No observations supplied")
    return batch


def import_session(conn, data: bytes, store_id: int, *, preview=False):
    batch = parse_csv(data, store_id)
    with conn.transaction():
        # Serialize writers across the read-model refresh and replay check.
        conn.execute("LOCK TABLE rfid_imports IN SHARE ROW EXCLUSIVE MODE")
        skus = {
            r[0]
            for r in conn.execute(
                "SELECT sku FROM inventory_snapshots WHERE store_id=%s AND week_of=%s",
                batch.key[:2],
            )
        }
        if not skus:
            raise InvalidBatch("No book snapshot for this store and week")
        supplied = batch.zeros | {item[0] for item in batch.tags.values()}
        if batch.kind == "full" and supplied != skus:
            raise InvalidBatch(
                "Full count must cover each snapshot SKU, including explicit zeros"
            )
        if (
            batch.kind == "search"
            and not conn.execute(
                "SELECT 1 FROM scan_sessions WHERE store_id=%s AND week_of=%s AND kind='full'",
                batch.key[:2],
            ).fetchone()
        ):
            raise Conflict("Import the full count before a search")

        registered = {
            epc: (sku, unit)
            for epc, sku, unit in conn.execute(
                "SELECT epc,sku,unit_id FROM rfid_tags WHERE store_id=%s AND epc=ANY(%s)",
                (store_id, list(batch.tags)),
            )
        }
        if not supplied <= skus or any(
            epc not in registered or registered[epc][0] != item[0]
            for epc, item in batch.tags.items()
        ):
            raise InvalidBatch("Unknown EPC or mismatched store and SKU")

        previous = conn.execute(
            """SELECT session_id FROM scan_sessions
            LEFT JOIN rfid_imports USING(store_id,week_of,kind)
            WHERE store_id=%s AND week_of=%s AND kind=%s""",
            batch.key,
        ).fetchone()
        if previous:
            if previous[0] != batch.session_id:
                raise Conflict("This count or search already exists")
            saved = {
                epc: (sku, hits, rssi)
                for epc, sku, hits, rssi in conn.execute(
                    """
                SELECT epc,sku,read_count,peak_rssi FROM rfid_readings
                JOIN rfid_tags USING(store_id,sku,unit_id)
                WHERE store_id=%s AND week_of=%s AND kind=%s""",
                    batch.key,
                )
            }
            if saved != batch.tags:
                raise Conflict("A replay cannot change an accepted session")
        elif conn.execute(
            "SELECT 1 FROM rfid_imports WHERE store_id=%s AND session_id=%s",
            (store_id, batch.session_id),
        ).fetchone():
            raise Conflict("Session ID has already been used for another cut")

        total = sum(item[1] for item in batch.tags.values())
        if not previous and not preview:
            conn.execute("INSERT INTO scan_sessions VALUES (%s,%s,%s)", batch.key)
            with conn.cursor().copy(
                "COPY rfid_readings(store_id,week_of,kind,sku,unit_id,read_count,peak_rssi) FROM STDIN"
            ) as stream:
                for epc, (sku, hits, rssi) in batch.tags.items():
                    stream.write_row((*batch.key, sku, registered[epc][1], hits, rssi))
            conn.execute(
                """INSERT INTO rfid_imports
                (store_id,week_of,kind,session_id,unique_tags,total_reads)
                VALUES (%s,%s,%s,%s,%s,%s)""",
                (*batch.key, batch.session_id, len(batch.tags), total),
            )
            prepare_history(conn, refresh=True)
        return {
            "status": "unchanged" if previous else "preview" if preview else "imported",
            "store_id": store_id,
            "week_of": batch.week.isoformat(),
            "kind": batch.kind,
            "session_id": batch.session_id,
            "unique_tags": len(batch.tags),
            "total_reads": total,
            "duplicate_rows": batch.duplicates,
        }
