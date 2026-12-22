"""Exercise containers, an isolated restore and teardown under a unique project."""

import os
import secrets
import subprocess

import httpx

from inventory import ROOT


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

    compose("config", "--quiet")
    try:
        compose("up", "--build", "--wait", "--wait-timeout", "150")
        host = compose("port", "web", "3000", capture=True).decode().strip()
        origin = "http://" + host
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
                record[k]
                for k in ("on_hand", "initial_units", "verified_units", "pending")
            ] == [10, 8, 9, 1]
            reply = (
                client.post(
                    "/api/stores/1/ask",
                    headers={"Origin": origin},
                    json={
                        "question": "Which RFID sessions were imported on 2026-01-19?"
                    },
                )
                .raise_for_status()
                .json()
            )
            assert [row["total_reads"] for row in reply["sources"]] == [27, 9]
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
