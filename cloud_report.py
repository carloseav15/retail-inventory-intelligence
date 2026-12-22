"""One-off synthetic acceptance check. No listener or model calls."""

import json
import os

import psycopg

from app.rfid import import_session
from inventory import ROOT
from rfid_demo import initialize


def report(conn):
    initialize(conn)
    for kind in ("full", "search"):
        import_session(conn, (ROOT / f"examples/{kind}.csv").read_bytes(), 1)
    row = conn.execute("""SELECT on_hand,initial_units,verified_units,pending
        FROM count_evidence WHERE week_of='2026-01-19' AND sku='CHR-100' AND store_id=1""").fetchone()
    if row != (10, 8, 9, 1):
        raise RuntimeError("RFID check failed")
    return dict(zip(("expected", "initial", "verified", "pending"), row, strict=True))


if __name__ == "__main__":
    import boto3

    with psycopg.connect("", connect_timeout=10) as db:
        payload = report(db)
    boto3.client("s3").put_object(
        Bucket=os.environ["REPORT_BUCKET"],
        Key="reports/rfid.json",
        Body=json.dumps(payload).encode(),
        ContentType="application/json",
    )
    print("Synthetic RFID check passed", payload)
