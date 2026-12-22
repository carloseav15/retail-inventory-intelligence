"""Generate isolated, reproducible PostgreSQL datasets for the retail demo."""

import argparse
from contextlib import contextmanager
from pathlib import Path

import psycopg
from psycopg import sql

ROOT = Path(__file__).resolve().parent
PRODUCTS = [
    ("CHR-100", "Cypress Patio Chair"),
    ("TBL-200", "Cypress Dining Table"),
    ("UMB-300", "Tidewater Umbrella"),
    ("LAN-400", "Harbor Solar Lantern"),
    ("CUS-500", "Seagrass Seat Cushion"),
    ("PLN-600", "Coral Stone Planter"),
]


@contextmanager
def database(path):
    import pgserver

    path.mkdir(mode=0o700, parents=True, exist_ok=True)
    server = pgserver.get_server(path.resolve())
    with psycopg.connect(server.get_uri()) as conn:
        yield conn


def prepare_imports(conn):
    if not conn.execute("SELECT to_regclass('rfid_imports')").fetchone()[0]:
        conn.execute((ROOT / "sql/imports.sql").read_text())


def prepare_history(conn, *, refresh=False):
    """Install the read model in the selected dataset, including phase 1 datasets."""
    exists = conn.execute("SELECT to_regclass('weekly_evidence')").fetchone()[0]
    if exists and not refresh:
        return
    # Bulk loads can finish before autovacuum collects the first planner statistics.
    conn.execute("ANALYZE inventory_snapshots, scan_sessions, rfid_readings")
    if exists:
        conn.execute("REFRESH MATERIALIZED VIEW weekly_evidence")
    else:
        conn.execute((ROOT / "sql/reconciliation.sql").read_text())
    conn.execute("ANALYZE weekly_evidence")


def generate(conn, schema, stores, products, weeks, seed, *, refresh=False):
    config = (stores, products, weeks, seed)
    name = sql.Identifier(schema)
    with conn.transaction():
        exists = conn.execute(
            "SELECT 1 FROM pg_namespace WHERE nspname=%s", (schema,)
        ).fetchone()
        if not exists:
            conn.execute(sql.SQL("CREATE SCHEMA {}").format(name))
        conn.execute(sql.SQL("SET search_path TO {}").format(name))
        if exists:
            current = conn.execute(
                "SELECT stores,products,weeks,seed FROM scenario"
            ).fetchone()
            if current != config:
                raise ValueError(
                    "Dataset parameters differ. Choose a new --dataset name."
                )
            prepare_imports(conn)
            prepare_history(conn, refresh=refresh)
            return
        conn.execute((ROOT / "sql/schema.sql").read_text())
        conn.execute(
            "INSERT INTO scenario(stores,products,weeks,seed) VALUES (%s,%s,%s,%s)",
            config,
        )
        with conn.cursor() as cur:
            cur.executemany(
                "INSERT INTO products VALUES (%s,%s,%s)",
                [(sku, title, 25 + i * 10) for i, (sku, title) in enumerate(PRODUCTS)],
            )
        conn.execute((ROOT / "sql/generate.sql").read_text())
        prepare_imports(conn)
        prepare_history(conn)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--refresh-history", action="store_true")
    parser.add_argument("--dataset", default="sample")
    for key, default in [("stores", 2), ("products", 100), ("weeks", 8), ("seed", 42)]:
        parser.add_argument("--" + key, type=int, default=default)
    args = parser.parse_args()
    if not (
        args.dataset.isascii()
        and args.dataset.isidentifier()
        and len(args.dataset) <= 40
    ):
        parser.error("Use a short identifier as dataset name.")
    schema = "demo_" + args.dataset
    with database(ROOT / ".local/db") as conn:
        generate(
            conn,
            schema,
            args.stores,
            args.products,
            args.weeks,
            args.seed,
            refresh=args.refresh_history,
        )
        print("Dataset:", schema)
        for table in [
            "stores",
            "products",
            "inventory_snapshots",
            "orders",
            "scan_sessions",
            "rfid_tags",
            "rfid_readings",
            "weekly_evidence",
        ]:
            print(
                table,
                conn.execute(
                    sql.SQL("SELECT count(*) FROM {}").format(sql.Identifier(table))
                ).fetchone()[0],
            )
        row = conn.execute("""SELECT on_hand,initial_units,verified_units,pending FROM count_evidence
        WHERE store_id=1 AND week_of='2026-01-05' AND sku='CHR-100'""").fetchone()
        if row != (10, 8, 9, 1):
            raise RuntimeError("Unexpected reference count")
        print("CHR-100 (expected, initial, verified, pending):", row)


if __name__ == "__main__":
    main()
