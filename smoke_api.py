"""Start a temporary loopback server and exercise the annual dataset over HTTP."""

import json
import os
import secrets
import socket
import threading
import time
from contextlib import contextmanager

import httpx
import uvicorn


@contextmanager
def live_server():
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        server = uvicorn.Server(uvicorn.Config("app.main:app", log_level="warning"))
        thread = threading.Thread(
            target=server.run, kwargs={"sockets": [sock]}, daemon=True
        )
        thread.start()
        try:
            deadline = time.monotonic() + 15
            while not server.started:
                if not thread.is_alive() or time.monotonic() > deadline:
                    raise RuntimeError(
                        "API did not start. Verify the dataset and access settings."
                    )
                time.sleep(0.05)
            yield f"http://127.0.0.1:{sock.getsockname()[1]}"
        finally:
            server.should_exit = True
            thread.join(timeout=10)


def main():
    token = secrets.token_hex(32)
    os.environ.update(
        RII_AGENT_MODE="local", RII_DATASET="annual", RII_KEYS=json.dumps({token: [1]})
    )
    with (
        live_server() as url,
        httpx.Client(
            base_url=url,
            timeout=7,
            trust_env=False,
        ) as c,
    ):
        assert c.get("/health").json() == {"database_ready": True}
        assert c.get("/stores").status_code == 401
        c.headers["Authorization"] = f"Bearer {token}"
        assert c.get("/stores/2/orders").status_code == 403
        for path in [
            "reconciliation?week_of=2026-01-05&sku=CHR-100",
            "reconciliation/history/TBL-200",
            "search-queue",
            "products",
            "inventory",
            "orders",
            "sessions",
            "readings?week_of=2026-01-05",
            "inventory?week_of=2026-01-05&sku=CHR-100",
        ]:
            response = c.get("/stores/1/" + path)
            response.raise_for_status()
            data = response.json()
            assert data["records"]
            if path.startswith("reconciliation?"):
                assert data["records"][0]["recovered_units"] == 1
            if path.startswith("reconciliation/history"):
                assert data["records"][0]["consecutive_weeks"] == 52
            if path == "search-queue":
                assert all(
                    r["action"] == "search" and r["pending"] > 0
                    for r in data["records"]
                )
            if path == "inventory":
                assert data["total_matches"] == 10000
            if path.startswith("inventory?"):
                (row,) = data["records"]
                assert (
                    row["on_hand"],
                    row["initial_units"],
                    row["verified_units"],
                    row["pending"],
                ) == (10, 8, 9, 1)
            print(
                path,
                response.status_code,
                round(response.elapsed.total_seconds() * 1000, 1),
                "ms",
            )
        score = c.get("/stores/1/scorecard").raise_for_status().json()
        assert score["products"] == 10000

        def ask(question):
            return (
                c.post("/stores/1/ask", json={"question": question})
                .raise_for_status()
                .json()
            )

        assert ask("Weekly summary")["sources"] == [score]
        queue = ask("What should I search for?")
        assert (
            queue["truncated"]
            and queue["tool_calls"][0]["matches"] == score["search_lines"]
        )
        assert queue["sources"] == c.get("/stores/1/search-queue").json()["records"]
        history = ask("Historial de TBL-200")
        assert len(history["sources"]) == 52 and len(history["sessions"]) == 53
        print("Assistant verified: weekly summary, search queue and 52 historical cuts")
        for lang in ("en", "es"):
            export = c.get(
                "/stores/1/search-queue.csv", params={"language": lang}
            ).raise_for_status()
            assert len(export.text.splitlines()) == 1 + score["search_lines"]
        print("Annual store 1, final week:", score)


if __name__ == "__main__":
    main()
