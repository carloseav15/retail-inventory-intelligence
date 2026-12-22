# Inventory IQ · Phase 10 audit

December 22, 2026 · Apple Silicon · Synthetic data only

## Acceptance result

The January 19 RFID scenario for store 1 passed. The book count for CHR-100 was 10. The first 27 reads identified eight distinct units. The search recorded nine reads and found one additional unit. The final count was nine, with one missing unit worth $25. Replaying the imports left two sessions. The browser history, search queue, CSV and PostgreSQL evidence agree. The dbt store totals show one recovery and one unit outstanding.

## Corrections and regression coverage

- The web assistant previously defaulted to the latest count even when viewing a past week. Historical queries could include later sessions. The selected date now limits counts, SKU history and evidence. An explicit ISO date takes precedence. Orders keep their final status. Seven API regression cases cover this behavior. In Chrome the January 5 history contained one cut and two sessions.
- Interrupting the Python launcher alone could leave Next.js listening. The launcher now owns the server process group. A targeted interrupt released the port after the HTTP checks.
- The Docker check now probes the engine before teardown can hide a startup failure. The HTTP checks also run independently and cover the CSV and assistant history.
- The report validator can now detect stale exports even if the HTML and Power BI model agree with each other.

## Verification record

| Area | Evidence |
| --- | --- |
| Python and PostgreSQL | 86 tests passed, including idempotence, store permissions and pg_dump/pg_restore into a second local cluster. Ruff passed. Annual HTTP smoke passed. |
| Next.js | TypeScript and production build passed. The local production proxy passed store restrictions, import rejection, queue, CSV and assistant checks. Chrome verified overview, SKU detail and historical assistant results. |
| Analytics | Each dbt run passed three models and nine tests. The RFID run covered five store weeks. The annual run covered 2.6 million product observations. All 260 annual rows matched the embedded exports. ZIP, field references and 16 Microsoft schema validations passed. |
| Swift | Four tests passed on macOS, including live retry. Swift 6 compiled and linked the arm64 simulator binary against the iOS 26.5 SDK. |
| Infrastructure | Terraform format, validation and two mocked tests passed. Docker Compose configuration parsed. No AWS resources were provisioned. |

## Repeat the cross-checks

Follow the README to generate the annual and RFID datasets, import both example files and build the web app. Keep the annual exports in place when checking for drift. The comparison rebuilds the local annual dbt models without regenerating exports.

```sh
uv run --locked pytest -q
uv run --locked python smoke_api.py
uv run --locked python mobile_demo.py --check
(cd analytics && uv run --locked python build.py rfid && uv run --locked python validate.py --compare-db)
uv run --locked python web_demo.py --dataset rfid --stores 1 --port 3101
```

In a second terminal at the repository root run the following, then stop the launcher with Ctrl+C.

```sh
uv run --locked python -c "from check_stack import verify_web; verify_web('http://127.0.0.1:3101')"
```

## Outstanding validation

- Reconnect the external Docker data volume and rerun `bash checks.sh`. Docker Desktop could not open its virtual disk during this audit. Container startup and container restore remain unverified in this run.
- Install the iPhone simulator runtime to exercise the interface. Physical Zebra hardware was outside this test.
- Check visuals, refresh and DAX in Power BI Desktop on Windows. The embedded data comparison cannot execute DAX.
- Verify the previous AWS teardown and delayed costs after account recovery. The live model provider was not exercised.
