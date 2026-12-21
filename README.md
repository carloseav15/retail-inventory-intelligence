# Retail Inventory Intelligence

Phase 1 builds synthetic weekly inventory history in a local PostgreSQL database. It connects a fictional order catalog to physical counts, reservations and targeted RFID searches. All customers, prices, tags and observations are simulated. No workplace files, live readers, external APIs or cloud accounts are required.

## Run the sample

Use Python 3.12 and uv as a non-root user. Tested on Apple Silicon with PostgreSQL 16 via pgserver. The bundled database runs on a Unix socket, keeps its files in the ignored `.local/db` directory and stops when the client exits. Use it only for local development.

```sh
uv sync --locked --python 3.12
uv run python inventory.py
uv run pytest -q
uv run ruff check
```

The default `demo_sample` schema contains two stores, 100 products and eight weeks starting Monday, January 5, 2026. Store 1 expects ten CHR-100 chairs, with two reserved for an order. Eight are available to sell on paper. The full count verifies eight physical units. A targeted search sees tag 8 again and finds tag 9. Nine units are now verified, leaving one outstanding. The next full count finds ten. A separate TBL-200 example always has one surplus unit.

## Inspect the history

```sh
uv run python - <<'PY'
from inventory import ROOT, database
with database(ROOT / ".local/db") as db:
    for row in db.execute("""
        SELECT week_of, on_hand, reserved, initial_units, verified_units, pending
        FROM demo_sample.count_evidence
        WHERE store_id=1 AND sku='CHR-100'
        ORDER BY week_of
    """):
        print(row)
PY
```

## Reproduce the larger dataset

```sh
uv run python inventory.py --dataset annual --stores 5 --products 10000 --weeks 52 --seed 42
```

Allow several GB of free space. Supported ranges are 1–5 stores, 6–10,000 products and 2–52 weeks. Choose a new dataset name for different parameters. Each dataset is created atomically in its own schema. Repeating the command with the same parameters reuses the saved data. There is no automatic deletion or replacement.

## Data model and assumptions

- The first six fictional SKUs and order fields come from the [order and inventory agent](https://github.com/carloseav15/order-inventory-agent). The additional products and weekly snapshots are generated in SQL. Each store gets one sample order per week. Order status represents the end of the scenario, while reservations are recorded at each weekly cut.
- Each snapshot is keyed by store, Monday and SKU. The generator simulates independent weekly observations, not a movement ledger. Prices are illustrative.
- A store can have one full session and one follow-up search per week in this version. Each simulated unit has one stable tag within its store and SKU. Readings represent distinct observations per session. Repeated observations across sessions are counted only once per week.
- `count_evidence` is a verification view. Positive pending means unverified units, a negative value means surplus. Physical evidence never updates book stock. No cause or monetary loss is inferred.
- [Schema](sql/schema.sql) · [Generator](sql/generate.sql) · [Database tests](test_inventory.py)

Future phases will introduce the API, reconciliation workflow, import validation, assistant, web reports and mobile client. This repository currently contains only the data foundation.
