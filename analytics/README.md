# Inventory IQ · Weekly review

The checked-in [Power BI project](powerbi/Inventory.pbip) includes 52 weeks for five fictional stores. Keep both sibling folders with the project. Open the PBIP in Power BI Desktop on Windows and choose Refresh to load its embedded Power Query data. This snapshot has no live connection to PostgreSQL. Refresh reads the same aggregate data until the export is regenerated.

## Reproduce

Generate the annual dataset from the [repository instructions](../README.md) first. Use the separate locked environment below from the repository root.

```sh
cd analytics
uv sync --locked
uv run --locked python build.py annual
uv run --locked python validate.py
```

The annual build replaces generated definitions under powerbi, Weekly-review.html and Inventory-IQ.zip. Save manual Desktop edits elsewhere before rebuilding. Open the HTML directly in a browser for an independent offline view. It shows up to twelve weeks ending at the selected week. Click a bar to move the cutoff.

Run `uv run --locked python build.py rfid` after the RFID walkthrough to test the smaller scenario without replacing the annual exports. The local database must exist under .local/db. Each build reads demo_<dataset> and writes bi_<dataset> over the project socket.

## How to read the numbers

- stg_counts joins weekly evidence with product prices. weekly_store groups by store and week. weekly_portfolio compares consecutive weeks with identical store coverage.
- Pending value counts missing units at synthetic retail prices. Gross exposure also counts surplus at its absolute value. Neither represents realized losses.
- Repeated cases have at least two consecutive discrepant weeks. Persistent cases have at least three. Recurrence divides repeats by open cases. Recovery divides physically recovered units by initial missing units. Zero denominators yield blank DAX ratios.
- Cards and detail use the latest selected ISO week. The trend evaluates each week separately. Period recoveries sums recovery events across selected weeks.

## Validation

Nine dbt tests cover keys, invariants and comparisons to operational reconciliation at store and portfolio level. The validator compares both embedded datasets, checks field references and archive contents, and fetches Microsoft JSON schemas over HTTPS. It does not run Power Query, evaluate DAX or render visuals.

For the annual seed 42 dataset, check Desktop after refresh against these controls.

| Week | Stores | Short | Pending USD | Gross USD | Recovered |
|---|---|---:|---:|---:|---:|
| 2026-12-28 | All | 4,060 | 425,410 | 425,585 | 0 |
| 2026-12-28 | Demo Store 1 | 840 | 87,514 | 87,549 | 0 |
| 2026-01-05 | Demo Store 1 | 816 | 86,034 | 86,069 | 1 |

For all stores on December 28, recurrence should be 318 / 4,065 (7.8%). Clear the week slicer to check the full trend and recovery chart. Native Desktop validation remains pending.

To compare existing exports with the current annual database, run `uv run --locked python validate.py --compare-db` from this directory before regenerating the exports. This rebuilds local dbt models and leaves the report files intact.
