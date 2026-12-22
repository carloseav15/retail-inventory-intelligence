"""Run a single-user read-only demo on loopback. No persistent access tokens."""

import argparse
import json
import os
import secrets
import signal
import subprocess

from inventory import ROOT
from local_server import live_server


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dataset", default="annual")
    parser.add_argument("--stores", type=int, nargs="+", default=[1, 2, 3, 4, 5])
    parser.add_argument("--port", type=int, default=3100)
    parser.add_argument("--dev", action="store_true")
    parser.add_argument("--model", action="store_true")
    args = parser.parse_args()
    token = secrets.token_hex(32)
    os.environ.pop("RII_IMPORT_KEYS", None)
    os.environ.update(
        RII_KEYS=json.dumps({token: args.stores}),
        RII_AGENT_MODE="model" if args.model else "local",
        RII_DATASET=args.dataset,
    )
    with live_server() as url:
        env = {
            k: v
            for k, v in os.environ.items()
            if k in {"PATH", "HOME", "TMPDIR", "LANG", "LC_ALL", "TERM"}
        }
        env.update(RII_API_URL=url, RII_WEB_TOKEN=token, NEXT_TELEMETRY_DISABLED="1")
        # Own the whole process group so stopping the launcher also stops
        # Next.js workers, including when the signal only reaches Python.
        command = [
            "node",
            "node_modules/next/dist/bin/next",
            "dev" if args.dev else "start",
            "--hostname",
            "127.0.0.1",
            "-p",
            str(args.port),
        ]
        with subprocess.Popen(
            command, cwd=ROOT / "web", env=env, start_new_session=True
        ) as server:
            try:
                if server.wait():
                    raise subprocess.CalledProcessError(server.returncode, command)
            except KeyboardInterrupt:
                if server.poll() is None:
                    os.killpg(server.pid, signal.SIGTERM)
                    try:
                        server.wait(timeout=5)
                    except subprocess.TimeoutExpired:
                        os.killpg(server.pid, signal.SIGKILL)


if __name__ == "__main__":
    main()
