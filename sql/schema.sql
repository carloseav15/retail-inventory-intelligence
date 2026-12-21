CREATE TABLE scenario (
    singleton boolean PRIMARY KEY DEFAULT true CHECK (singleton),
    stores int NOT NULL CHECK (stores BETWEEN 1 AND 5),
    products int NOT NULL CHECK (products BETWEEN 6 AND 10000),
    weeks int NOT NULL CHECK (weeks BETWEEN 2 AND 52),
    seed int NOT NULL
);
CREATE TABLE stores (store_id int PRIMARY KEY, name text NOT NULL);
CREATE TABLE products (
    sku text PRIMARY KEY,
    name text NOT NULL,
    unit_price numeric(10,2) NOT NULL CHECK (unit_price > 0)
);
CREATE TABLE inventory_snapshots (
    store_id int REFERENCES stores,
    week_of date,
    sku text REFERENCES products,
    on_hand int NOT NULL CHECK (on_hand >= 0),
    reserved int NOT NULL CHECK (reserved BETWEEN 0 AND on_hand),
    available int GENERATED ALWAYS AS (on_hand - reserved) STORED,
    PRIMARY KEY (store_id, week_of, sku)
);
CREATE TABLE orders (
    order_id text PRIMARY KEY,
    store_id int NOT NULL REFERENCES stores,
    customer text NOT NULL,
    status text NOT NULL CHECK (status IN ('processing','shipped','delivered','delayed','cancelled')),
    ordered_on date NOT NULL,
    promised_on date NOT NULL CHECK (promised_on >= ordered_on),
    delay_reason text
);
CREATE TABLE order_lines (
    order_id text REFERENCES orders,
    sku text REFERENCES products,
    quantity int NOT NULL CHECK (quantity > 0),
    PRIMARY KEY (order_id, sku)
);
CREATE TABLE scan_sessions (
    store_id int REFERENCES stores,
    week_of date,
    kind text CHECK (kind IN ('full','search')),
    PRIMARY KEY (store_id, week_of, kind)
);
-- Each synthetic EPC represents exactly one unit throughout this dataset.
CREATE TABLE rfid_tags (
    store_id int REFERENCES stores,
    sku text REFERENCES products,
    unit_id int CHECK (unit_id > 0),
    epc text UNIQUE NOT NULL,
    PRIMARY KEY (store_id, sku, unit_id)
);
CREATE TABLE rfid_readings (
    store_id int,
    week_of date,
    kind text,
    sku text,
    unit_id int,
    PRIMARY KEY (store_id, week_of, kind, sku, unit_id),
    FOREIGN KEY (store_id, week_of, kind) REFERENCES scan_sessions,
    FOREIGN KEY (store_id, week_of, sku) REFERENCES inventory_snapshots,
    FOREIGN KEY (store_id, sku, unit_id) REFERENCES rfid_tags
);
CREATE VIEW count_evidence AS
SELECT i.store_id, i.week_of, i.sku, i.on_hand, i.reserved, i.available,
       count(*) FILTER (WHERE r.kind='full') AS initial_units,
       count(DISTINCT r.unit_id) AS verified_units,
       i.on_hand - count(DISTINCT r.unit_id) AS pending
FROM inventory_snapshots i
JOIN scan_sessions s ON (s.store_id,s.week_of,s.kind)=(i.store_id,i.week_of,'full')
LEFT JOIN rfid_readings r ON (r.store_id,r.week_of,r.sku)=(i.store_id,i.week_of,i.sku)
GROUP BY i.store_id, i.week_of, i.sku;
