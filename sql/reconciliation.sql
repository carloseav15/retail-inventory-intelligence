-- One evidence row per completed count and SKU. Searching alone is not a count.
CREATE MATERIALIZED VIEW weekly_evidence AS
WITH history AS (
    SELECT store_id, sku, week_of, on_hand, initial_units, verified_units, pending,
           lag(week_of) OVER timeline AS last_cut,
           lag(pending) OVER timeline AS last_gap,
           lag(on_hand) OVER timeline AS last_book,
           bool_or(verified_units > 0) OVER timeline AS ever_seen
    FROM count_evidence
    WINDOW timeline AS (PARTITION BY store_id, sku ORDER BY week_of)
), runs AS (
    SELECT *,
        CASE WHEN week_of-last_cut=7 THEN last_gap END AS previous_pending,
        CASE WHEN week_of-last_cut=7 THEN last_book END AS previous_on_hand,
        CASE WHEN week_of-last_cut=7 AND sign(last_gap)=sign(pending)
             THEN NULL ELSE week_of END AS run_start
    FROM history
)
SELECT store_id, week_of, sku, on_hand, initial_units, verified_units, pending,
       previous_pending, previous_on_hand, ever_seen,
       CASE WHEN pending=0 THEN 0 ELSE 1 + (week_of - max(run_start) OVER
           (PARTITION BY store_id, sku ORDER BY week_of))/7 END AS consecutive_weeks
FROM runs;

CREATE UNIQUE INDEX weekly_by_store ON weekly_evidence(store_id,week_of,sku);
CREATE INDEX weekly_by_product ON weekly_evidence(store_id,sku,week_of);

CREATE VIEW reconciliation AS
WITH changes AS (
    SELECT w.*, p.name AS product, p.unit_price,
           abs(pending)*p.unit_price AS variance_value,
           greatest(on_hand-initial_units,0) - greatest(pending,0) AS recovered_units,
           CASE WHEN pending>0 THEN 'short' WHEN pending<0 THEN 'over' ELSE 'balanced' END AS direction,
           CASE
             WHEN pending=0 AND previous_pending<>0 THEN 'resolved'
             WHEN pending=0 THEN 'balanced'
             WHEN previous_pending IS NULL THEN 'baseline'
             WHEN previous_pending=0 THEN 'new'
             WHEN sign(previous_pending)<>sign(pending) THEN 'reversed'
             ELSE 'repeated'
           END AS transition,
           CASE WHEN pending<0 THEN 'verify_surplus'
                WHEN pending>0 AND NOT ever_seen THEN 'review_record'
                WHEN pending>0 THEN 'search'
                ELSE 'none' END AS action
    FROM weekly_evidence w JOIN products p USING(sku)
)
SELECT *,
       CASE WHEN pending<>0 THEN NULL
            WHEN recovered_units>0 THEN 'search_verified'
            WHEN transition='resolved' AND previous_on_hand<>on_hand
                 AND previous_on_hand-previous_pending=verified_units THEN 'book_changed'
            WHEN transition='resolved' THEN 'recount_or_mixed'
       END AS resolution_evidence,
       CASE WHEN action='search' THEN
           CASE WHEN consecutive_weeks>=3 OR transition='reversed' THEN 1
                WHEN consecutive_weeks=2 OR recovered_units>0 THEN 2
                ELSE 3 END
       END AS priority
FROM changes;
