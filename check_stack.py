"""Exercise containers, an isolated restore and teardown under a unique project."""

import csv
import io
import os
import secrets
import subprocess

import httpx

from inventory import ROOT


def verify_web(origin):
    with httpx.Client(base_url=origin, trust_env=False, timeout=15) as client:
        assert client.get("/").status_code == 200
        assert client.get("/api/stores/2/orders").status_code == 403
        assert client.post("/api/stores/1/imports").status_code == 404
        (record,) = (
            client.get("/api/stores/1/search-queue")
            .raise_for_status()
            .json()["records"]
        )
        assert [
            record[k] for k in ("on_hand", "initial_units", "verified_units", "pending")
        ] == [10, 8, 9, 1]
        reply = (
            client.post(
                "/api/stores/1/ask",
                headers={"Origin": origin},
                json={"question": "Which RFID sessions were imported on 2026-01-19?"},
            )
            .raise_for_status()
            .json()
        )
        assert [row["total_reads"] for row in reply["sources"]] == [27, 9]

        export = client.get(
            "/api/stores/1/search-queue.csv?week_of=2026-01-19"
        ).raise_for_status()
        (row,) = csv.DictReader(io.StringIO(export.text))
        assert row["SKU"] == record["sku"] == "CHR-100"
        assert [int(row[k]) for k in ("Expected", "Verified", "Missing")] == [10, 9, 1]
        early = "2026-01-05"
        history = (
            client.post(
                "/api/stores/1/ask",
                headers={"Origin": origin},
                json={
                    "question": "Show the count history for CHR-100",
                    "selected_week": early,
                },
            )
            .raise_for_status()
            .json()
        )
        assert [item["week_of"] for item in history["sources"]] == [early]
        assert {item["week_of"] for item in history["sessions"]} == {early}


def main():
    project = "iq" + secrets.token_hex(6)
    env = dict(os.environ)
    for key in ("DB_PASSWORD", "READER_PASSWORD", "WEB_TOKEN"):
        env[key] = secrets.token_hex(32)

    def compose(*args, data=None, capture=False):
        return subprocess.run(
            ["docker", "compose", "-p", project, "-f", "compose.yaml", *args],
            env=env,
            cwd=ROOT,
            check=True,
            input=data,
            stdout=subprocess.PIPE if capture else None,
        ).stdout

    # Avoid masking a missing daemon with a second error during teardown.
    subprocess.run(["docker", "info", "--format", "{{.ServerVersion}}"], check=True)
    compose("config", "--quiet")
    try:
        compose("up", "--build", "--wait", "--wait-timeout", "150")
        host = compose("port", "web", "3000", capture=True).decode().strip()
        origin = "http://" + host
        verify_web(origin)
        db = ("exec", "-T", "db")
        dump = compose(
            *db, "pg_dump", "-U", "postgres", "-Fc", "inventory", capture=True
        )
        compose(*db, "createdb", "-U", "postgres", "recovered")
        compose(*db, "pg_restore", "-U", "postgres", "-e", "-d", "recovered", data=dump)
        result = compose(
            *db,
            "psql",
            "-U",
            "postgres",
            "-d",
            "recovered",
            "-Atc",
            "SELECT pending FROM demo_rfid.count_evidence WHERE week_of='2026-01-19' AND sku='CHR-100' AND store_id=1",
            capture=True,
        )
        assert result.strip() == b"1"
        print("Web, authorization, assistant, RFID and restored database passed.")
    finally:
        compose("down", "--volumes", "--remove-orphans", "--rmi", "local")


if __name__ == "__main__":
    main()
