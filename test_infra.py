"""Offline tests for the external PG adapter, synthetic task and access role."""

import json
import secrets

import httpx
import psycopg
import pytest

from cloud_report import report
from container_seed import seed
from inventory import database
from local_server import live_server


def test_report_retry(tmp_path):
    with database(tmp_path / "db") as conn:
        for _ in range(2):
            assert report(conn) == {
                "expected": 10,
                "initial": 8,
                "verified": 9,
                "pending": 1,
            }
            conn.commit()
        assert conn.execute("select count(*) from rfid_imports").fetchone() == (2,)


def test_read_only_stack(tmp_path, monkeypatch):
    token = secrets.token_hex(32)
    password = secrets.token_hex(32)
    with database(tmp_path / "db") as conn:
        seed(conn, password)
        conn.commit()
        settings = {
            "PGHOST": conn.info.host,
            "PGPORT": str(conn.info.port),
            "PGDATABASE": conn.info.dbname,
            "PGUSER": "iq_reader",
            "PGPASSWORD": password,
            "RII_POSTGRES": "external",
            "RII_KEYS": json.dumps({token: [1]}),
            "RII_AGENT_MODE": "local",
            "RII_DATASET": "rfid",
        }
        for key, value in settings.items():
            monkeypatch.setenv(key, value)
        with (
            psycopg.connect("") as reader,
            pytest.raises(psycopg.errors.InsufficientPrivilege),
        ):
            reader.execute("DELETE FROM demo_rfid.rfid_imports WHERE false")
        with (
            live_server() as url,
            httpx.Client(
                base_url=url,
                headers={"Authorization": f"Bearer {token}"},
                trust_env=False,
            ) as client,
        ):
            assert client.get("/health").status_code == 200
            assert client.get("/stores/2/orders").status_code == 403
            assert (
                client.get("/stores/1/search-queue").json()["records"][0]["pending"]
                == 1
            )


def test_portable_restore(tmp_path):
    """Recover the disposable database into a separate PostgreSQL cluster."""
    import subprocess
    from pathlib import Path

    import pgserver

    tools = Path(pgserver.__file__).parent / "pginstall/bin"
    with (
        database(tmp_path / "source") as source,
        database(tmp_path / "restore") as target,
    ):
        expected = report(source)
        source.commit()
        archive = subprocess.check_output(
            [tools / "pg_dump", "-Fc", "--no-acl", source.info.dsn]
        )
        subprocess.run(
            [
                tools / "pg_restore",
                "--exit-on-error",
                "--no-owner",
                "-d",
                target.info.dsn,
            ],
            input=archive,
            check=True,
        )
        row = target.execute("""SELECT on_hand, initial_units, verified_units, pending
                                FROM demo_rfid.count_evidence WHERE store_id=1 AND sku='CHR-100'
                                AND week_of='2026-01-19'""").fetchone()
        assert row == tuple(expected.values())
        assert target.execute(
            "SELECT count(*) FROM demo_rfid.rfid_imports"
        ).fetchone() == (2,)
