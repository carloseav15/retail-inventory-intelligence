"""Serve the Android demo or check its sync against disposable PostgreSQL."""

import argparse
import json
import os
import secrets
import subprocess
import tempfile
import threading
from contextlib import nullcontext
from pathlib import Path

from app import main
from inventory import ROOT, database
from local_server import live_server
from rfid_demo import initialize

PORT = 8128  # Matches API_URL in android/app/build.gradle.kts


def tokens(path):
    """Keep demo tokens between launches, so an installed app stays valid."""
    if not path.is_file():
        path.parent.mkdir(parents=True, exist_ok=True)
        path.touch(mode=0o600)
        path.write_text(json.dumps([secrets.token_hex(32) for _ in range(2)]))
    return json.loads(path.read_text())


def gradle(*arguments, **settings):
    subprocess.run(
        ["./gradlew", "--console=plain", *arguments],
        cwd=ROOT / "android",
        env={**os.environ, **settings},
        check=True,
    )


def verify(conn):
    assert (
        conn.execute("""SELECT on_hand,initial_units,verified_units,pending
        FROM count_evidence WHERE week_of='2026-01-19' AND sku='CHR-100' AND store_id=1""").fetchone()
        == (
            10,
            8,
            9,
            1,
        )
    )
    assert conn.execute(
        "SELECT kind,unique_tags,total_reads FROM rfid_imports ORDER BY kind"
    ).fetchall() == [("full", 8, 27), ("search", 2, 9)]
    print(
        "PostgreSQL verified 10 expected, 8 counted, 9 verified, 1 pending, 2 imports."
    )


def run(mode):
    workspace = (
        nullcontext(ROOT / ".local/android")
        if mode == "serve"
        else tempfile.TemporaryDirectory(dir="/tmp")
    )
    with workspace as directory:
        main.ROOT = Path(directory)
        read_key, import_key = tokens(main.ROOT / "tokens.json")
        os.environ.update(
            RII_KEYS=json.dumps({read_key: [1]}),
            RII_IMPORT_KEYS=json.dumps({import_key: [1]}),
            RII_AGENT_MODE="local",
            RII_DATASET="rfid",
        )
        keys = {"IQ_READ_KEY": read_key, "IQ_IMPORT_KEY": import_key}
        with database(main.ROOT / ".local/db") as conn:
            initialize(conn)
            conn.commit()
            with live_server(port=0 if mode == "check" else PORT) as url:
                if mode == "check":
                    gradle(
                        "testDebugUnitTest",
                        "--rerun",
                        "--tests",
                        "*LiveApiTest",
                        IQ_TEST_URL=url,
                        **keys,
                    )
                    verify(conn)
                elif mode == "device":
                    gradle("uninstallDebug", "connectedDebugAndroidTest", **keys)
                    verify(conn)
                else:
                    gradle("installDebug", **keys)
                    print(f"API ready on {url}. Open Inventory IQ. Ctrl-C stops it.")
                    try:
                        threading.Event().wait()
                    except KeyboardInterrupt:
                        pass


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group()
    group.add_argument(
        "--check",
        action="store_const",
        const="check",
        dest="mode",
        help="run the JVM sync test against the real API, no emulator needed",
    )
    group.add_argument(
        "--device",
        action="store_const",
        const="device",
        dest="mode",
        help="run the instrumented test on a connected emulator",
    )
    parser.set_defaults(mode="serve")
    run(parser.parse_args().mode)
