INSERT INTO stores SELECT n, 'Demo Store ' || n FROM scenario, generate_series(1,stores) n;
-- Original six fictional products are supplied by Python.
INSERT INTO products
SELECT 'SIM-' || lpad(n::text,5,'0'), 'Sample item ' || n, 5 + (n * 17 % 200)
FROM scenario, generate_series(7,products) n;

CREATE TEMP TABLE periods ON COMMIT DROP AS
SELECT store_id, date '2026-01-05' + 7*n AS week_of, n
FROM scenario CROSS JOIN stores CROSS JOIN generate_series(0,weeks-1) n;

INSERT INTO orders
SELECT 'SO-' || store_id || '-' || n, store_id, 'Example buyer ' || store_id,
       CASE WHEN n=weeks-1 THEN 'processing' WHEN n%4=0 THEN 'delayed' ELSE 'delivered' END,
       week_of, week_of+4, CASE WHEN n%4=0 AND n<weeks-1 THEN 'Carrier delay' END
FROM periods CROSS JOIN scenario;
INSERT INTO order_lines SELECT order_id, 'CHR-100', 2 FROM orders;

-- Deterministic per-key variation remains stable across query plans.
CREATE TEMP TABLE counts ON COMMIT DROP AS
WITH samples AS (
    SELECT store_id, week_of, sku, n,
           ('x'||left(md5(concat_ws(':',seed,store_id,n,sku)),8))::bit(32)::bigint AS h
    FROM periods CROSS JOIN products CROSS JOIN scenario
)
SELECT store_id, week_of, sku,
       CASE WHEN sku='CHR-100' THEN 10 ELSE (h%5)::int END AS expected,
       CASE WHEN sku='CHR-100' THEN 2 ELSE 0 END AS reserved,
       CASE WHEN store_id=1 AND sku='CHR-100' AND n=0 THEN -2
            WHEN sku='CHR-100' THEN 0
            WHEN sku='TBL-200' THEN 1
            WHEN h/5%10=0 AND h%5>0 THEN -1
            ELSE 0 END AS delta
FROM samples;

INSERT INTO inventory_snapshots(store_id,week_of,sku,on_hand,reserved)
SELECT store_id,week_of,sku,expected,reserved FROM counts;
INSERT INTO scan_sessions SELECT store_id,week_of,'full' FROM periods;
INSERT INTO scan_sessions VALUES (1,'2026-01-05','search');

INSERT INTO rfid_tags
SELECT store_id, sku, u, concat_ws('-', 'DEMO', store_id,sku,u)
FROM (SELECT store_id,sku,max(expected+greatest(delta,0)) AS capacity
      FROM counts GROUP BY store_id,sku) c
CROSS JOIN LATERAL generate_series(1,capacity) u;

INSERT INTO rfid_readings
SELECT store_id,week_of,'full',sku,u
FROM counts CROSS JOIN LATERAL generate_series(1,expected+delta) u;
-- Tag 8 was already seen. Tag 9 is newly verified. Tag 10 remains missing.
INSERT INTO rfid_readings VALUES
(1,'2026-01-05','search','CHR-100',8),
(1,'2026-01-05','search','CHR-100',9);
