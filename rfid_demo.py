"""Prepare a fictional open cut, preview files or import them locally."""

import argparse
import json
from pathlib import Path

from psycopg import sql

from app.rfid import MAX_BYTES, InvalidBatch, import_session
from inventory import ROOT, database, generate


def initialize(conn):
    """Keep the two generated weeks intact. Use a new third cut for the examples."""
    generate(conn, "demo_rfid", 2, 6, 2, 42)
    conn.execute("""
        INSERT INTO inventory_snapshots(store_id,week_of,sku,on_hand,reserved)
        SELECT 1, date '2026-01-19', sku,
               CASE WHEN sku='CHR-100' THEN 10 ELSE 0 END,
               CASE WHEN sku='CHR-100' THEN 2 ELSE 0 END
        FROM products ON CONFLICT DO NOTHING
    """)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["init", "preview", "import"])
    parser.add_argument("file", type=Path, nargs="?")
    parser.add_argument("--store", type=int, default=1)
    parser.add_argument("--dataset", default="rfid")
    args = parser.parse_args()
    if (
        not args.dataset.isascii()
        or not args.dataset.isidentifier()
        or len(args.dataset) > 40
    ):
        parser.error("Invalid dataset name")
    with database(ROOT / ".local/db") as conn:
        if args.action == "init":
            if args.dataset != "rfid" or args.file or args.store != 1:
                parser.error("init is only for the built-in demo")
            initialize(conn)
            print("Dataset rfid ready. Store 1, week of 2026-01-19.")
            return
        if not args.file:
            parser.error("Provide a synthetic session CSV")
        schema = "demo_" + args.dataset
        if not conn.execute(
            "SELECT 1 FROM pg_tables WHERE schemaname=%s AND tablename='rfid_imports'",
            (schema,),
        ).fetchone():
            parser.error("Initialize the dataset first")
        conn.execute(sql.SQL("SET search_path TO {}").format(sql.Identifier(schema)))
        try:
            with args.file.open("rb") as f:
                result = import_session(
                    conn,
                    f.read(MAX_BYTES + 1),
                    args.store,
                    preview=args.action == "preview",
                )
        except (OSError, InvalidBatch) as error:
            parser.error(str(error))
    print(json.dumps(result))


if __name__ == "__main__":
    main()
