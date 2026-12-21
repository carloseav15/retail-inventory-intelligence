-- Read counts are scanner metadata, never multipliers for physical inventory.
ALTER TABLE rfid_readings
    ADD COLUMN read_count integer CHECK (read_count > 0),
    ADD COLUMN peak_rssi smallint CHECK (peak_rssi BETWEEN -127 AND 0);

CREATE TABLE rfid_imports (
    store_id integer,
    week_of date,
    kind text,
    session_id text NOT NULL,
    imported_at timestamptz NOT NULL DEFAULT now(),
    unique_tags integer NOT NULL CHECK (unique_tags >= 0),
    total_reads bigint NOT NULL CHECK (total_reads >= unique_tags),
    PRIMARY KEY (store_id, week_of, kind),
    UNIQUE (store_id, session_id),
    FOREIGN KEY (store_id, week_of, kind) REFERENCES scan_sessions
);
