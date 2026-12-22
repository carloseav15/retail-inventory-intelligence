"""Exercise the cloud entrypoint locally with an isolated database and stubbed S3."""

import json
import os
import runpy
import tempfile
from pathlib import Path
from unittest.mock import patch

import boto3
from botocore.stub import Stubber

from inventory import ROOT, database


def rehearse():
    client = boto3.client(
        "s3",
        region_name="us-east-1",
        aws_access_key_id="stub",
        aws_secret_access_key="stub",
    )
    expected = {"expected": 10, "initial": 8, "verified": 9, "pending": 1}
    with (
        tempfile.TemporaryDirectory(dir="/tmp") as tmp,
        database(Path(tmp) / "db") as conn,
        Stubber(client) as stub,
    ):
        settings = {
            "PGHOST": conn.info.host,
            "PGPORT": str(conn.info.port),
            "PGUSER": conn.info.user,
            "PGDATABASE": conn.info.dbname,
            "REPORT_BUCKET": "inventory-iq-stub",
        }
        with (
            patch.dict(os.environ, settings, clear=True),
            patch.object(boto3, "client", return_value=client),
        ):
            for _ in range(2):
                stub.add_response(
                    "put_object",
                    {},
                    {
                        "Bucket": "inventory-iq-stub",
                        "Key": "reports/rfid.json",
                        "Body": json.dumps(expected).encode(),
                        "ContentType": "application/json",
                    },
                )
                runpy.run_path(str(ROOT / "cloud_report.py"), run_name="__main__")
            stub.assert_no_pending_responses()
            if conn.execute(
                "select count(*) from demo_rfid.rfid_imports"
            ).fetchone() != (2,):
                raise RuntimeError("Unexpected duplicate imports")
    print("Verified two local runs, two imports and the stubbed S3 payload.")


if __name__ == "__main__":
    rehearse()
