"""Rebuild a local dbt dataset. Never connects outside the project socket."""

import argparse
import os
import subprocess
from pathlib import Path

import pgserver
import psycopg
from psycopg import sql
from psycopg.rows import dict_row

HERE = Path(__file__).resolve().parent


def build(dataset):
    socket = HERE.parent / ".local/db"
    if not (socket / "PG_VERSION").exists():
        raise SystemExit("Generate the PostgreSQL demo first.")
    server = pgserver.get_server(socket)
    env = dict(
        os.environ,
        RII_PG_SOCKET=str(socket),
        RII_DATASET=dataset,
        DBT_SEND_ANONYMOUS_USAGE_STATS="false",
    )
    subprocess.run(
        ["dbt", "build", "--profiles-dir", ".", "--no-use-colors"],
        env=env,
        cwd=HERE,
        check=True,
    )
    with psycopg.connect(server.get_uri(), row_factory=dict_row) as db:
        db.read_only = True
        db.execute(
            sql.SQL("SET LOCAL search_path TO {}").format(
                sql.Identifier("bi_" + dataset)
            )
        )
        rows = db.execute(
            "select * from weekly_store order by week_of, store_id"
        ).fetchall()
        print(
            dataset,
            len(rows),
            "cuts",
            sum(r["products"] for r in rows),
            "product observations",
        )
        print(
            db.execute(
                "select * from weekly_portfolio order by week_of desc limit 1"
            ).fetchone()
        )
        return rows


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "dataset", choices=["annual", "sample", "rfid"], default="annual", nargs="?"
    )
    args = parser.parse_args()
    rows = build(args.dataset)
    if args.dataset == "annual":
        from report import report

        report(rows)
