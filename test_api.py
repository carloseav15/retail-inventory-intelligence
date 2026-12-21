import json
import secrets

import httpx
import psycopg
import pytest
from psycopg.rows import dict_row

from app import main
from app.tools import Toolbox, ToolError
from inventory import database, generate


@pytest.fixture(scope="module")
def dataset(tmp_path_factory):
    root = tmp_path_factory.mktemp("api")
    with database(root / ".local/db") as db:
        generate(db, "demo_sample", 2, 35, 3, 42)
        db.commit()
        yield root


@pytest.fixture
def anyio_backend():
    return "asyncio"


@pytest.fixture
async def client(dataset, monkeypatch):
    key = secrets.token_hex(32)
    monkeypatch.setattr(main, "ROOT", dataset)
    monkeypatch.setenv("RII_DATASET", "sample")
    monkeypatch.setenv("RII_KEYS", json.dumps({key: [1]}))
    async with (
        main.lifespan(main.app),
        httpx.AsyncClient(
            transport=httpx.ASGITransport(app=main.app),
            base_url="http://test",
            headers={"Authorization": f"Bearer {key}"},
        ) as session,
    ):
        yield session


pytestmark = pytest.mark.anyio


async def test_auth(client):
    assert (await client.get("/health")).json() == {"database_ready": True}
    assert (await client.get("/stores")).json() == [
        {"store_id": 1, "name": "Demo Store 1"}
    ]
    client.headers.clear()
    assert (await client.get("/stores")).status_code == 401
    client.headers["Authorization"] = "Bearer wrong"
    assert (await client.get("/stores/1/orders")).status_code == 401


@pytest.mark.parametrize(
    "path",
    ["products", "orders", "inventory", "sessions", "readings?week_of=2026-01-05"],
)
async def test_boundaries(client, path):
    assert (await client.get("/stores/2/" + path)).status_code == 403
    assert (
        await client.get("/stores/1/" + path, params={"store_id": 2})
    ).status_code == 422


async def test_reference(client):
    base = "/stores/1/"
    query = "?sku=chr-100&week_of=2026-01-05"
    result = (await client.get(base + "inventory" + query)).json()
    (row,) = result["records"]
    assert (
        row["on_hand"],
        row["available"],
        row["initial_units"],
        row["verified_units"],
        row["pending"],
    ) == (10, 8, 8, 9, 1)
    assert row["week_of"] == "2026-01-05"
    reads = (await client.get(base + "readings" + query)).json()["records"]
    assert len(reads) == 10 and len({r["epc"] for r in reads}) == 9
    assert {r["unit_id"] for r in reads if r["kind"] == "search"} == {8, 9}
    sessions = (await client.get(base + "sessions?kind=search")).json()["records"]
    assert sessions == [{"store_id": 1, "week_of": "2026-01-05", "kind": "search"}]
    latest = (await client.get(base + "inventory?sku=chr-100")).json()["records"][0]
    assert latest["week_of"] == "2026-01-19" and latest["pending"] == 0
    assert (await client.get(base + "inventory?week_of=2026-01-06")).json()[
        "records"
    ] == []


async def test_filters_and_paging(client):
    base = "/stores/1/"
    assert (await client.get(base + "orders?order_id=SO-2-0")).json()["records"] == []
    (order,) = (
        await client.get(base + "orders?sku=chr-100&customer=BUYER&status=processing")
    ).json()["records"]
    assert order["order_id"] == "SO-1-2" and order["items"][0]["quantity"] == 2
    first = (await client.get(base + "products")).json()
    second = (
        await client.get(base + "products", params={"offset": first["next_offset"]})
    ).json()
    assert second["next_offset"] is None
    assert len({p["sku"] for p in first["records"] + second["records"]}) == 35
    assert (
        len((await client.get(base + "products?product_name=patio")).json()["records"])
        == 1
    )


@pytest.mark.parametrize(
    "path",
    [
        "orders?status=unknown",
        "inventory?limit=101",
        "sessions?offset=-1",
        "inventory?week_of=invalid",
        "readings",
    ],
)
async def test_invalid_filters(client, path):
    assert (await client.get("/stores/1/" + path)).status_code == 422


async def test_agent_contract(client):
    with psycopg.connect(main.app.state.uri, row_factory=dict_row) as db:
        db.execute("SET LOCAL search_path TO demo_sample")
        tools = Toolbox(db, 1)
        assert {d["function"]["name"] for d in tools.definitions()} == {
            "search_orders",
            "check_inventory",
        }
        result = tools.run("check_inventory", '{"sku":" "}')
        assert result["total_matches"] == 35 and result["truncated"]
        assert (
            result["records"]
            == (await client.get("/stores/1/inventory")).json()["records"]
        )
        assert tools.run("search_orders", '{"order_id":"so-2-0"}')["records"] == []
        with pytest.raises(ToolError):
            tools.run("search_orders", '{"store_id":2}')
        with pytest.raises(ToolError):
            tools.run("other", "{}")


async def test_read_only(client):
    from starlette.requests import Request

    connection = main.connection(Request({"type": "http", "app": main.app}))
    try:
        db = next(connection)
        assert (
            db.execute("SHOW transaction_read_only").fetchone()["transaction_read_only"]
            == "on"
        )
    finally:
        connection.close()


async def test_configuration_required(monkeypatch):
    monkeypatch.delenv("RII_KEYS", raising=False)
    with pytest.raises(RuntimeError, match="RII_KEYS"):
        main.load_access()


async def test_multiple_stores(client):
    key = secrets.token_hex(32)
    main.app.state.keys[key] = {1, 2}
    client.headers["Authorization"] = f"Bearer {key}"
    assert [item["store_id"] for item in (await client.get("/stores")).json()] == [1, 2]
    results = (
        await client.get("/stores/2/inventory?sku=CHR-100&week_of=2026-01-05")
    ).json()
    assert results["records"][0]["verified_units"] == 10
    assert (await client.get("/stores/2/sessions?kind=search")).json()["records"] == []


@pytest.mark.parametrize(
    "route",
    [
        "reconciliation",
        "reconciliation/history/CHR-100",
        "scorecard",
        "search-queue",
        "search-queue.csv",
    ],
)
async def test_reconciliation_permissions(client, route):
    assert (await client.get("/stores/2/" + route)).status_code == 403


async def test_weekly_report(client):
    import csv

    base = "/stores/1/"
    week = {"week_of": "2026-01-05"}
    rows = (
        await client.get(base + "reconciliation", params={**week, "limit": 100})
    ).json()["records"]
    assert len(rows) == 35
    summary = (await client.get(base + "scorecard", params=week)).json()
    assert summary["gross_units"] == sum(abs(r["pending"]) for r in rows)
    assert summary["short_units"] + summary["over_units"] == summary["gross_units"]
    assert summary["gross_value"] == sum(r["variance_value"] for r in rows)
    assert summary["recovered_units"] == 1
    queue = (
        await client.get(base + "search-queue", params={**week, "limit": 100})
    ).json()["records"]
    assert queue == [r for r in rows if r["action"] == "search"]
    assert queue and len(queue) == summary["search_lines"]
    assert [r["priority"] for r in queue] == sorted(r["priority"] for r in queue)
    exports = []
    for lang in ["en", "es"]:
        response = await client.get(
            base + "search-queue.csv", params={**week, "language": lang}
        )
        assert response.headers["content-type"].startswith("text/csv")
        exports.append(list(csv.reader(response.text.splitlines())))
    assert exports[0][0] != exports[1][0] and exports[0][1:] == exports[1][1:]
    assert [r[2] for r in exports[0][1:]] == [r["sku"] for r in queue]


async def test_history(client):
    base = "/stores/1/"
    history = (await client.get(base + "reconciliation/history/chr-100?limit=2")).json()
    assert history["next_offset"] == 2
    assert history["records"][1]["resolution_evidence"] == "recount_or_mixed"
    assert history["records"][1]["recovered_units"] == 0
    data = (await client.get(base + "reconciliation?direction=over&min_weeks=3")).json()
    assert any(r["sku"] == "TBL-200" for r in data["records"])
    assert (await client.get(base + "scorecard?week_of=2026-01-06")).status_code == 404
    assert (
        await client.get(base + "reconciliation?direction=invalid")
    ).status_code == 422
