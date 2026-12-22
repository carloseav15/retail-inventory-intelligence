"""Seed the isolated RFID demo and grant only read access to the API."""

import os

import psycopg
from psycopg import sql

from app.rfid import import_session
from inventory import ROOT
from rfid_demo import initialize


def seed(conn, password):
    initialize(conn)
    for name in ("full", "search"):
        import_session(conn, (ROOT / f"examples/{name}.csv").read_bytes(), 1)
    if not conn.execute("SELECT 1 FROM pg_roles WHERE rolname='iq_reader'").fetchone():
        conn.execute("CREATE ROLE iq_reader LOGIN")
    conn.execute(
        sql.SQL("ALTER ROLE iq_reader PASSWORD {}").format(sql.Literal(password))
    )
    conn.execute("GRANT USAGE ON SCHEMA demo_rfid TO iq_reader")
    conn.execute("GRANT SELECT ON ALL TABLES IN SCHEMA demo_rfid TO iq_reader")


if __name__ == "__main__":
    with psycopg.connect("", connect_timeout=10) as db:
        seed(db, os.environ["READER_PASSWORD"])
