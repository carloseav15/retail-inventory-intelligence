# Retail Inventory Intelligence

The generator builds synthetic weekly inventory history in a local PostgreSQL database. It connects a fictional order catalog to physical counts, reservations and targeted RFID searches. All customers, prices, tags and observations are simulated. No workplace files, live readers, external APIs or cloud accounts are required.

## Inventory IQ architecture

![SwiftUI sends synthetic RFID sessions to FastAPI. PostgreSQL supplies the dashboard, assistant and weekly exports. The temporary AWS batch pilot runs separately.](docs/architecture.svg)

[Open the diagram](docs/architecture.svg) · [Read the verification record](AUDIT.md) · [Review the AWS pilot](infra/pilot-evidence.md)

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

## Run the API in read-only mode

Generate the sample above first. In a local shell, create a temporary token for store 1 and start a single server. Use the same shell for the example request.

```sh
TOKEN=$(uv run python -c 'import secrets; print(secrets.token_hex(32))')
export RII_KEYS=$(printf '{"%s":[1]}' "$TOKEN")
export RII_DATASET=sample
uv run uvicorn app.main:app --host 127.0.0.1 --port 8000 &
API_PID=$!
# Wait until Uvicorn reports startup complete.
curl -fsS -H "Authorization: Bearer $TOKEN" \
  'http://127.0.0.1:8000/stores/1/inventory?week_of=2026-01-05&sku=CHR-100'
kill "$API_PID"
unset RII_KEYS RII_DATASET TOKEN API_PID
```

Use `/docs` for interactive OpenAPI documentation. The public health probe at `/health` checks PostgreSQL. Data routes require a bearer token. The server reads `RII_KEYS` once at startup as a JSON map of random alphanumeric tokens (32+ characters) to allowed store ID lists. Missing configuration stops startup. Keys are for this local simulation only. Do not commit credentials. The server selects one dataset at startup, defaulting to sample. Choose annual after generating it above.

| GET route | Filters and behavior |
| --- | --- |
| /stores | Only stores granted to this token |
| /stores/{store_id}/products | sku, product_name (substring) |
| /stores/{store_id}/inventory | sku, product_name, week_of (latest by default). Includes reservations, availability and RFID evidence. |
| /stores/{store_id}/orders | order_id, customer (substring), status, sku. Includes all order lines. |
| /stores/{store_id}/sessions | week_of, kind (full or search) |
| /stores/{store_id}/readings | Required week_of, optional kind and sku. Returns synthetic EPCs. |

Use exact Monday dates such as 2026-01-05. Unmatched filters return an empty page. Store-specific lists accept limit (default 20, maximum 100) and offset. Follow next_offset until null. The first inventory and order pages also report total_matches. Missing or invalid credentials return 401, unauthorized stores 403, invalid filters 422 and unavailable connections or timeouts 503.

### Implementation and verification

The [toolbox](app/tools.py) adapts the order agent's search_orders and check_inventory calls to the same parameterized queries used by the API. Each GET request runs in a read-only PostgreSQL transaction with a five-second query timeout. Store selection stays outside tool arguments. Warehouse shipping eligibility and reorder thresholds are omitted because the new data model lacks that information. No model credentials or external calls are needed. Natural-language answers belong to phase 5.

REST combines the book snapshot and physical evidence in one inventory request. Defer GraphQL until a client needs flexible cross-resource selection. The local bearer map is a demonstration mechanism. Revisit identity, secret management and least-privilege database roles before any network deployment.

Run `uv run pytest -q` for isolated database and API tests. After generating the annual dataset, run `uv run python smoke_api.py` for a live HTTP check. It binds a temporary loopback port and shuts down on completion.

## Weekly reconciliation (phase 3)

Run the original generation command once for each existing dataset. It installs the [weekly evidence model](sql/reconciliation.sql) without replacing snapshots. The API reads precomputed counts. After a source change, run the same command with `--refresh-history` while the API is offline. The RFID importer refreshes the model automatically in the same transaction. The automatic install and explicit refresh do not update recorded stock.

For example, in an authenticated session use these GET routes under `/stores/1`:

| Route | Purpose |
| --- | --- |
| `/scorecard?week_of=2026-01-05` | Gross units, illustrative USD values, recoveries and lines by transition and action. Returns 404 for a missing count. |
| `/reconciliation?direction=short&min_weeks=3` | Persistent shortages. Also accepts week_of, sku, transition and action. |
| `/reconciliation?action=review_record` | Shortages with no observations of that SKU in this store up to the selected cut. |
| `/reconciliation/history/CHR-100` | Historical evidence for one product, newest first. |
| `/search-queue` | Paginated physical searches only. |
| `/search-queue.csv?language=es` | All search rows with Spanish headings. English is the default. |

Except for history, omit week_of to select the latest completed store count. Lists support limit and offset. The CSV includes the whole selected week.

### How to read a decision

- A positive gap is short, a negative gap is over. The report adds absolute values so opposite differences never cancel. Value is exposure at the synthetic unit price, not a loss.
- Compare the same store and SKU exactly seven days apart. A nonzero gap without a preceding count is a baseline. After balance it is new. A continuing sign is repeated and a changed sign is reversed. Missing weeks break streaks. A balanced SKU after a discrepancy is resolved.
- Only newly verified units within the same week's follow-up search count as recovered, capped at the initial shortage. A later balanced count alone proves no physical recovery. If only the book quantity changed, the label is book_changed. This does not establish why the book changed. Other cross-week closures are recount_or_mixed. No movements, damaged-tag states or individual unit expectations are inferred.
- A never-observed SKU shortage goes to record review. Surpluses require verification. Remaining shortages enter the physical queue. Demo priorities are P1 for reversals or at least three consecutive weeks, P2 for two weeks or partial recovery, P3 otherwise. Within priority, sort by descending exposure, descending streak and then SKU. These rules are illustrative.

## Import synthetic RFID sessions (phase 4)

Try the full cycle locally with a separate dataset. The two generated weeks are preserved. The initializer adds a store 1 book snapshot for January 19 with ten CHR-100 chairs and two reservations. It does not replace accepted sessions.

```sh
uv run python rfid_demo.py init
uv run python rfid_demo.py preview examples/full.csv
uv run python rfid_demo.py import examples/full.csv
uv run python rfid_demo.py import examples/search.csv
uv run python rfid_demo.py import examples/search.csv
```

The [count](examples/full.csv) has 27 reads of eight distinct chairs. The [search](examples/search.csv) has nine reads of tags 8 and 9. Tag 8 was already counted. Physical evidence now covers nine units, leaving one outstanding. The final replay returns `unchanged`. Use `RII_DATASET=rfid` with the server instructions above. See `/stores/1/imports` for provenance, `/stores/1/readings?week_of=2026-01-19&kind=search` for tag details and `/stores/1/search-queue` for remaining work.

### Input contract

- One UTF-8 CSV per session, up to 8 MiB. Use the exact example header. Only synthetic IDs and registered demo tags are accepted. Do not submit actual scanner exports or private data.
- A session ID starts with DEMO- and is unique per store. Every row must carry the same session, store, ISO week date and kind. A matching book snapshot must already exist. The CLI defaults to dataset rfid and store 1. Use `--dataset` and `--store` to target another prepared dataset.
- One full count and one subsequent search per store and week. A full count covers every snapshot SKU. A product with zero observations needs a row with blank EPC, read_count 0 and blank peak_rssi. Searches contain only observed tags. Omitted products in a search do not change the count.
- Use one aggregate row per tag, a positive read count and integer peak RSSI between -127 and 0. Identical duplicates collapse. Conflicting duplicates, unknown tags, mixed stores, incomplete counts and changes to accepted sessions reject the whole batch. Reordering does not affect replay detection.
- A transaction serializes imports, records the session and its observations, then rebuilds the weekly evidence. A failed refresh rolls back the entire import. This full rebuild can temporarily delay readers on larger datasets. Recorded stock and reservations are untouched. Re-run the original generator with matching parameters to upgrade older datasets once before importing.

### Optional local HTTP uploads

Keep the read token configuration above. To enable uploads, create a **different** token in the same shell before starting Uvicorn.

```sh
IMPORT_TOKEN=$(uv run python -c 'import secrets; print(secrets.token_hex(32))')
export RII_IMPORT_KEYS=$(printf '{"%s":[1]}' "$IMPORT_TOKEN")
export RII_DATASET=rfid
```

Send a raw CSV body to preview. Remove `?preview=true` to commit. Use the same route with the search file after accepting the full count.

```sh
curl -fsS -H "Authorization: Bearer $IMPORT_TOKEN" -H 'Content-Type: text/csv' \
  --data-binary @examples/full.csv 'http://127.0.0.1:8000/stores/1/imports?preview=true'
```

Uploads are disabled without the import mapping. Read keys cannot upload. Import keys cannot read. Scope is checked against the route and file. Invalid files return 422 and conflicting sessions return 409. Stop the server and unset both token variables and mappings after use. The integration suite exercises live loopback HTTP, concurrent replay and refresh rollback. No external reader is required.

## Ask the inventory assistant (phase 5)

The assistant adapts the [order agent](https://github.com/carloseav15/order-inventory-agent) to store-scoped PostgreSQL. It accepts one question at a time in English or Spanish. It has no write tools. Run the RFID example above through the search import, then start the API with `RII_DATASET=rfid` and your read token. The default `RII_AGENT_MODE=local` uses keyword rules and makes no provider requests.

```sh
curl -fsS -H "Authorization: Bearer $TOKEN" -H 'Content-Type: application/json' \
  -d '{"question":"How many CHR-100 units were recovered on 2026-01-19?"}' \
  http://127.0.0.1:8000/stores/1/ask
```

The two RFID sessions confirm eight units in the full count and one additional unit in the follow-up, leaving one pending. The two reserved units affect commercial availability only.

| Example | Read-only lookup |
| --- | --- |
| What is the status of SO-1-1? | search_orders |
| Inventory for CHR-100 on 2026-01-19 | check_inventory |
| Show the count history of CHR-100 | sku_history |
| Weekly summary for 2026-01-19 | weekly_summary |
| Which items had a surplus for two consecutive weeks on 2026-01-12? | list_discrepancies |
| What should I search for first? | search_queue |
| Which RFID sessions were imported on 2026-01-19? | rfid_sessions |

Use one store, at most one product or order code and one exact ISO weekly cut. Without a date in the question, weekly queries use the optional JSON field `selected_week` (YYYY-MM-DD) or the latest cut. A date limits SKU history to that week and earlier. SKU history returns up to 52 completed weeks. Orders reflect the scenario's final status. Multi-store comparisons, arbitrary date ranges and monthly totals are outside this version. Set the optional JSON field `language` to `en` or `es` to override language detection.

### Model planning and evidence

Set `RII_AGENT_MODE=model` and supply `GROQ_API_KEY` through your local environment before startup for model-based routing. The optional watsonx adapter uses `uv sync --extra watsonx`, `LLM_PROVIDER=watsonx`, `WATSONX_API_KEY` and `WATSONX_PROJECT_ID`. Only Groq has been exercised with a live provider. Use synthetic questions only. The provider sees the question, instructions and tool schemas, never database rows or authorization headers. No provider key is needed for tests. In model mode the per-process limits default to 15 questions per visitor IP per hour and 60 per day. The counters reset on restart.

The model selects a single typed lookup. Direct SKU recovery uses a local inventory query. Session questions can fall back to local routing if the model returns no call. Responses expose the actual planner. SQL results and deterministic formatting supply the numbers. Check the returned filters to confirm how a question was interpreted. The server validates explicit SKU, order and date references and binds every query to the authorized store. Each answer uses a single read-only database snapshot.

- `outcome` distinguishes answered, no_data, no_lookup and unverified. Missing evidence never implies a zero count.
- `tool_calls` lists the lookup, filters and total matches. The answer previews up to five rows. `sources` contains up to 20 rows or 52 historical cuts. `truncated` indicates more rows than returned.
- `sessions` identifies the store, cut and session kind, plus the import ID and read total when available. Generated sessions have no raw read total. A session covers the whole store, so its tag count is not a single product's verified count.

The server uses direct function calls within FastAPI. A separate MCP service is deferred until another client needs tool discovery. Any future adapter must preserve per-request store authorization and keep imports outside the assistant.

Run `uv run pytest -q` for offline provider tests, authorization, SQL and live loopback RFID checks. Run `uv run python smoke_api.py` against the annual dataset to compare the assistant to the existing reporting endpoints.

## Inventory IQ web workspace (phase 6)

Next.js and TypeScript provide a local read-only dashboard. Generate the annual dataset first, or use the RFID fixture described above. From the repository root with Node.js and npm installed:

```sh
npm --prefix web ci
npm --prefix web run build
uv run --locked python web_demo.py
```

Open [the annual dashboard](http://127.0.0.1:3100). The launcher starts FastAPI on a temporary loopback port and Next.js on the selected port. Use Ctrl+C to stop both. Add `--dev` for Next.js development. The default assistant uses local rules. To use model planning, configure the provider for FastAPI and pass `--model`.

For the small RFID example, after importing both files, run the following in a second terminal:

```sh
uv run --locked python web_demo.py --dataset rfid --stores 1 --port 3101
```

Open [the RFID demo](http://127.0.0.1:3101). Select the January 19, 2026 week and check CHR-100 in Products, RFID sessions, Search queue and Reports. Ask the assistant how many CHR-100 units were recovered on 2026-01-19 and expand its evidence. The expected result is one recovered and one still missing.

### Scope and verification

- The sidebar covers overview, products, orders, RFID sessions, discrepancies, search queue, reports and assistant. Open the operator profile to inspect permitted stores. The store and date selectors drive weekly views. Orders show final status. The assistant uses the selected week for counts and as the cutoff for SKU history. An explicit YYYY-MM-DD date overrides it.
- The trend chart compares new and resolved cases across up to twelve completed weeks. Case breakdown includes both open and resolved cases. Variance value is gross stock exposure, not a loss. Product history is limited to the selected cut and earlier. CSV downloads include the entire weekly search queue.
- This is a single-user loopback demo. Everyone with access to the local web port shares the store scope selected at launch. No public deployment, login administration, or import writes are exposed. Next.js uses a temporary server-only read token. The assistant uses the same store permissions as the reports.
- The interface adapts Matchinmo's modal, list/detail and style conventions and the order agent's question, suggestion and source inspection patterns. Neither existing app is a runtime dependency.
- Use `npm --prefix web run check`, `npm --prefix web run build`, `uv run --locked pytest -q` and `uv run python smoke_api.py` for checks. Next.js generates next-env.d.ts on startup or build.

## Weekly analytics

The [analytics project](analytics/README.md) builds tested dbt models from local PostgreSQL, an offline HTML review and an editable [Power BI project](analytics/powerbi/Inventory.pbip) with synthetic store-week aggregates.

## SwiftUI reader

Run `uv run --locked python mobile_demo.py` on macOS for the [offline RFID walkthrough](mobile/README.md). Use `uv run --locked python mobile_demo.py --check` for the Swift and PostgreSQL retry checks.

## Android app

The [Kotlin and Compose client](android/README.md) shows a store's products, counts offline with a simulated reader and syncs without duplicates. Run `uv run --locked python android_demo.py --check` for its PostgreSQL retry check, no emulator needed.

## Containers and infrastructure

Run `bash checks.sh` for local CI including an isolated Docker restore and mocked Terraform tests. The [infrastructure guide](infra/README.md) covers prerequisites, pricing assumptions and shutdown. AWS provisioning is separate from CI.

See the [Phase 10 audit](AUDIT.md) for verified results, remaining platform checks and reproducible cross-checks.
