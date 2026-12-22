"""Launch the SwiftUI demo or check Swift retries against disposable PostgreSQL."""

import argparse
import json
import os
import plistlib
import secrets
import shutil
import subprocess
import tempfile
from contextlib import nullcontext
from pathlib import Path

from app import main
from inventory import ROOT, database
from local_server import live_server
from rfid_demo import initialize


def mac_app():
    """Bundle the SwiftPM executable so macOS can identify its windows."""
    folder = ROOT / "mobile"
    subprocess.run(["swift", "build"], cwd=folder, check=True)
    build = folder / ".build/debug"
    contents = build / "InventoryIQ.app/Contents"
    binary = contents / "MacOS/InventoryIQ"
    binary.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(build / "InventoryIQ", binary)
    (contents / "Info.plist").write_bytes(
        plistlib.dumps(
            {
                "CFBundleExecutable": "InventoryIQ",
                "CFBundleIdentifier": "com.inventoryiq.demo.mac",
                "CFBundleName": "InventoryIQ",
                "CFBundlePackageType": "APPL",
                "CFBundleVersion": "1",
            }
        )
    )
    return binary


def run(check):
    token = secrets.token_hex(32)
    os.environ.update(
        RII_KEYS=json.dumps({secrets.token_hex(32): [1]}),
        RII_IMPORT_KEYS=json.dumps({token: [1]}),
        RII_AGENT_MODE="local",
        RII_DATASET="rfid",
    )
    workspace = (
        tempfile.TemporaryDirectory(dir="/tmp")
        if check
        else nullcontext(ROOT / ".local/handheld")
    )
    with workspace as directory:
        main.ROOT = Path(directory)
        with database(main.ROOT / ".local/db") as conn:
            initialize(conn)
            conn.commit()
            with live_server(port=0 if check else 8128) as url:
                settings = (
                    {"IQ_TEST_KEY": token, "IQ_TEST_PORT": url.split(":")[-1]}
                    if check
                    else {"IQ_DEMO_TOKEN": token}
                )
                subprocess.run(
                    ["swift", "test"] if check else [mac_app()],
                    cwd=ROOT / "mobile",
                    env={**os.environ, **settings},
                    check=True,
                )
            if check:
                assert (
                    conn.execute("""SELECT on_hand,initial_units,verified_units,pending
                    FROM count_evidence WHERE week_of='2026-01-19' AND sku='CHR-100' AND store_id=1""").fetchone()
                    == (10, 8, 9, 1)
                )
                assert conn.execute("SELECT count(*) FROM rfid_imports").fetchone() == (
                    2,
                )
                print(
                    "PostgreSQL verified 10 expected, 8 counted, 9 verified, 1 pending, 2 imports."
                )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true")
    run(parser.parse_args().check)
