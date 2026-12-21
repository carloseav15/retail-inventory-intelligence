"""Integration checks against a disposable PostgreSQL cluster and fictional CSVs."""

import asyncio
import json
import secrets

import httpx
import pytest

from app import main, rfid
from inventory import ROOT, database
from local_server import live_server
from rfid_demo import initialize

FULL = (ROOT / "examples/full.csv").read_bytes()
SEARCH = (ROOT / "examples/search.csv").read_bytes()
CUT = "2026-01-19"


@pytest.fixture(scope="module")
def cluster(tmp_path_factory):
    with database(tmp_path_factory.mktemp("rfid") / "db") as conn:
        initialize(conn)
        conn.commit()
        yield conn


@pytest.fixture
def db(cluster):
    with cluster.transaction(force_rollback=True):
        yield cluster


@pytest.mark.parametrize(
    "file",
    [
        b"",
        FULL.splitlines()[0],
        b"\xff",
        FULL[:-1] + b",extra",
        FULL.replace(b"full", b"search", 1),
        FULL.replace(b"2026-01-19", b"2026-01-20", 1),
        FULL.replace(b"DEMO-1-CHR-100-1", b"DEMO-1-CHR-100-99"),
        FULL.replace(b"CHR-100,DEMO", b"TBL-200,DEMO", 1),
        FULL.replace(b",-63", b",-128"),
        FULL.replace(b",4,-63", b",0,-63"),
        FULL.replace(b",1,2026", b",2,2026"),
        FULL.replace(b"DEMO-1-CHR-100-2", b"DEMO-1-CHR-100-1"),
        b"\n".join(FULL.splitlines()[:-1]),
        FULL + b"DEMO-FULL-01,1,2026-01-19,full,CHR-100,,0,\n",
        FULL.replace(b"DEMO-1-CHR-100-1", b"DEMO-2-CHR-100-1"),
        FULL.replace(b"2026-01-19", b"2026-02-09"),
        b"x" * (rfid.MAX_BYTES + 1),
    ],
    ids=lambda data: f"csv-{len(data)}",
)
def test_invalid_rows_are_atomic(db, file):
    with pytest.raises(rfid.InvalidBatch):
        rfid.import_session(db, file, 1)
    assert db.execute(
        "SELECT count(*) FROM scan_sessions WHERE week_of=%s", (CUT,)
    ).fetchone() == (0,)


def test_refresh_failure_rolls_back_everything(db, monkeypatch):
    def fail(*args, **kwargs):
        raise RuntimeError("simulated failure")

    monkeypatch.setattr(rfid, "prepare_history", fail)
    with pytest.raises(RuntimeError, match="simulated failure"):
        rfid.import_session(db, FULL, 1)
    assert db.execute("SELECT count(*) FROM rfid_imports").fetchone() == (0,)
    assert db.execute(
        "SELECT count(*) FROM rfid_readings WHERE week_of=%s", (CUT,)
    ).fetchone() == (0,)


def test_replay_and_provenance(db):
    with pytest.raises(rfid.Conflict):
        rfid.import_session(db, SEARCH, 1)
    with pytest.raises(rfid.Conflict):
        rfid.import_session(db, FULL.replace(b"2026-01-19", b"2026-01-12"), 1)
    result = rfid.import_session(db, FULL + FULL.splitlines()[1] + b"\n", 1)
    assert (result["unique_tags"], result["total_reads"], result["duplicate_rows"]) == (
        8,
        27,
        1,
    )
    with pytest.raises(rfid.Conflict):
        rfid.import_session(db, FULL.replace(b"-63", b"-50"), 1)
    with pytest.raises(rfid.Conflict):
        rfid.import_session(db, SEARCH.replace(b"DEMO-SEARCH", b"DEMO-FULL"), 1)
    lines = FULL.splitlines()
    reordered = b"\xef\xbb\xbf" + b"\r\n".join([lines[0], *reversed(lines[1:])])
    assert rfid.import_session(db, reordered, 1)["status"] == "unchanged"


def test_api_round_trip(tmp_path, monkeypatch):
    with database(tmp_path / ".local/db") as conn:
        initialize(conn)
        conn.commit()
        reader, writer = secrets.token_hex(24), secrets.token_hex(24)
        monkeypatch.setattr(main, "ROOT", tmp_path)
        monkeypatch.setenv("RII_DATASET", "rfid")
        monkeypatch.setenv("RII_KEYS", json.dumps({reader: [1]}))
        monkeypatch.setenv("RII_IMPORT_KEYS", json.dumps({writer: [1]}))
        with live_server() as server:
            asyncio.run(round_trip(reader, writer, server))


async def round_trip(reader, writer, server):
    headers = {"Authorization": f"Bearer {writer}", "Content-Type": "text/csv"}
    url = "/stores/1/imports"
    async with (
        httpx.AsyncClient(
            trust_env=False,
            base_url=server,
            headers={"Authorization": f"Bearer {reader}"},
        ) as client,
    ):
        assert (await client.post(url, content=FULL)).status_code == 403
        assert (
            await client.post("/stores/2/imports", headers=headers, content=FULL)
        ).status_code == 403
        assert (
            await client.post(url, headers=headers, content=SEARCH)
        ).status_code == 409
        assert (
            await client.post(url, headers=headers, content=FULL[:50])
        ).status_code == 422
        assert (
            await client.post(url + "?preview=true", headers=headers, content=FULL)
        ).json()["status"] == "preview"
        assert (await client.get(url)).json()["records"] == []
        responses = await asyncio.gather(
            *(client.post(url, headers=headers, content=FULL) for _ in range(2))
        )
        assert sorted(r.json()["status"] for r in responses) == [
            "imported",
            "unchanged",
        ]
        assert (await client.get("/stores/1/scorecard")).json()["short_units"] == 2
        for expected in ("imported", "unchanged"):
            assert (await client.post(url, headers=headers, content=SEARCH)).json()[
                "status"
            ] == expected
            summary = (await client.get("/stores/1/scorecard")).json()
            assert (summary["recovered_units"], summary["short_units"]) == (1, 1)
        assert len((await client.get(url)).json()["records"]) == 2
        reading = (
            await client.get(f"/stores/1/readings?week_of={CUT}&kind=search")
        ).json()["records"][1]
        assert (reading["epc"], reading["read_count"], reading["peak_rssi"]) == (
            "DEMO-1-CHR-100-9",
            6,
            -49,
        )
        (item,) = (await client.get("/stores/1/search-queue")).json()["records"]
        assert (
            item["on_hand"],
            item["initial_units"],
            item["verified_units"],
            item["pending"],
        ) == (10, 8, 9, 1)


def test_assistant_uses_imported_sessions(tmp_path, monkeypatch):
    with database(tmp_path / ".local/db") as conn:
        initialize(conn)
        rfid.import_session(conn, FULL, 1)
        rfid.import_session(conn, SEARCH, 1)
        conn.commit()
        reader = secrets.token_hex(24)
        monkeypatch.setattr(main, "ROOT", tmp_path)
        monkeypatch.setenv("RII_DATASET", "rfid")
        monkeypatch.setenv("RII_AGENT_MODE", "local")
        monkeypatch.setenv("RII_KEYS", json.dumps({reader: [1]}))
        with (
            live_server() as server,
            httpx.Client(
                base_url=server,
                headers={"Authorization": f"Bearer {reader}"},
                trust_env=False,
            ) as client,
        ):
            reply = (
                client.post(
                    "/stores/1/ask",
                    json={
                        "question": "¿Cuántas unidades de CHR‑100 faltan el 2026-01-19?"
                    },
                )
                .raise_for_status()
                .json()
            )
            assert reply["outcome"] == "answered"
            assert {x["session_id"] for x in reply["sessions"]} == {
                "DEMO-FULL-01",
                "DEMO-SEARCH-01",
            }
            assert "Pendientes: 1" in reply["answer"]
            (source,) = reply["sources"]
            assert (
                tuple(
                    source[k]
                    for k in ("on_hand", "initial_units", "verified_units", "pending")
                )
                == conn.execute(
                    "SELECT on_hand,initial_units,verified_units,pending FROM count_evidence WHERE week_of=%s AND sku='CHR-100' AND store_id=1",
                    (CUT,),
                ).fetchone()
                == (10, 8, 9, 1)
            )
            scans = client.post(
                "/stores/1/ask",
                json={"question": "Which RFID sessions were imported on 2026-01-19?"},
            ).json()
            assert [x["total_reads"] for x in scans["sources"]] == [27, 9]
