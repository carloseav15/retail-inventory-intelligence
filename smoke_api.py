"""Start a temporary loopback server and exercise the annual dataset over HTTP."""

import json
import os
import secrets
import socket
import threading
import time

import httpx
import uvicorn


def main():
    token = secrets.token_hex(32)
    os.environ.update(RII_DATASET="annual", RII_KEYS=json.dumps({token: [1]}))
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
                        "API did not start. Generate the annual dataset first."
                    )
                time.sleep(0.05)
            with httpx.Client(
                base_url=f"http://127.0.0.1:{sock.getsockname()[1]}",
                timeout=7,
                trust_env=False,
            ) as c:
                assert c.get("/health").json() == {"database_ready": True}
                assert c.get("/stores").status_code == 401
                c.headers["Authorization"] = f"Bearer {token}"
                assert c.get("/stores/2/orders").status_code == 403
                for path in [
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
        finally:
            server.should_exit = True
            thread.join(timeout=10)


if __name__ == "__main__":
    main()
