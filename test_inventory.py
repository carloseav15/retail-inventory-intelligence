import psycopg
import pytest

from inventory import database, generate


@pytest.fixture(scope="module")
def conn(tmp_path_factory):
    with database(tmp_path_factory.mktemp("pg")) as db:
        db.autocommit = True
        yield db


def test_reference_case(conn):
    generate(conn, "reference", 1, 6, 2, 42)
    rows = conn.execute("""
        SELECT on_hand, reserved, available, initial_units, verified_units, pending
        FROM count_evidence WHERE sku='CHR-100' ORDER BY week_of
    """).fetchall()
    assert rows == [(10, 2, 8, 8, 9, 1), (10, 2, 8, 10, 10, 0)]
    assert conn.execute(
        "SELECT count(*) FROM count_evidence WHERE pending=-1 AND sku='TBL-200'"
    ).fetchone() == (2,)
    assert conn.execute(
        "SELECT count(*) FROM rfid_readings WHERE kind='search'"
    ).fetchone() == (2,)


def test_deterministic_and_repeatable(conn):
    def history(name, seed):
        generate(conn, name, 2, 50, 5, seed)
        return conn.execute(
            "SELECT * FROM count_evidence ORDER BY store_id,week_of,sku"
        ).fetchall()

    first = history("sample", 42)
    assert len(first) == 500
    assert first == history("sample", 42) == history("replica", 42)
    assert first != history("variant", 99)
    with pytest.raises(ValueError):
        history("sample", 99)
    assert history("sample", 42) == first
    assert conn.execute(
        "SELECT count(*) FROM orders JOIN order_lines USING(order_id)"
    ).fetchone() == (10,)


def test_reject_duplicate_and_invalid_evidence(conn):
    generate(conn, "integrity", 1, 6, 2, 7)
    with pytest.raises(psycopg.errors.UniqueViolation):
        conn.execute("INSERT INTO rfid_readings SELECT * FROM rfid_readings LIMIT 1")
    with pytest.raises(psycopg.errors.ForeignKeyViolation):
        conn.execute(
            "INSERT INTO rfid_readings VALUES (1,'2026-01-05','full','CHR-100',999)"
        )
    with pytest.raises(psycopg.errors.CheckViolation):
        conn.execute("UPDATE inventory_snapshots SET reserved=on_hand+1")


def test_rollback(conn):
    with pytest.raises(psycopg.errors.CheckViolation):
        generate(conn, "retry", 1, 5, 2, 42)
    generate(conn, "retry", 1, 6, 2, 42)
    assert conn.execute("SELECT count(*) FROM products").fetchone() == (6,)


def test_weekly_decisions(conn):
    """Controlled fixture for changes that independent random snapshots cannot prove."""
    from psycopg.rows import dict_row

    from inventory import prepare_history

    generate(conn, "decisions", 2, 6, 8, 42)
    # Plain book changes, a reversal, two repeats, then a missing full count.
    conn.execute("""
        UPDATE inventory_snapshots SET on_hand=CASE week_of
        WHEN '2026-01-12' THEN 12
        WHEN '2026-01-19' THEN 10
        WHEN '2026-01-26' THEN 9
        ELSE 11 END
        WHERE sku='CHR-100' AND store_id=1 AND week_of>'2026-01-05'
    """)
    conn.execute("""
        DELETE FROM rfid_readings WHERE store_id=1 AND week_of='2026-02-16';
        DELETE FROM scan_sessions WHERE store_id=1 AND week_of='2026-02-16';
        DELETE FROM rfid_readings WHERE store_id=1 AND sku='LAN-400' AND week_of<'2026-01-19';
        UPDATE inventory_snapshots SET on_hand=1 WHERE store_id=1 AND sku='LAN-400' AND week_of<'2026-01-19';
        INSERT INTO rfid_readings VALUES (1,'2026-01-05','search','CHR-100',10);
    """)
    with conn.transaction():
        prepare_history(conn, refresh=True)
    with conn.cursor(row_factory=dict_row) as cur:
        rows = cur.execute(
            "SELECT * FROM reconciliation WHERE store_id=1 AND sku='CHR-100' ORDER BY week_of"
        ).fetchall()
        assert [r["transition"] for r in rows] == [
            "balanced",
            "new",
            "resolved",
            "new",
            "reversed",
            "repeated",
            "baseline",
        ]
        assert (
            rows[0]["recovered_units"] == 2
            and rows[0]["resolution_evidence"] == "search_verified"
        )
        assert (
            rows[2]["resolution_evidence"] == "book_changed"
            and rows[2]["recovered_units"] == 0
        )
        assert rows[3]["action"] == "verify_surplus" and rows[3]["priority"] is None
        assert rows[4]["priority"] == 1 and rows[5]["consecutive_weeks"] == 2
        assert (
            rows[-1]["previous_pending"] is None and rows[-1]["consecutive_weeks"] == 1
        )
        unseen = cur.execute(
            "SELECT * FROM reconciliation WHERE store_id=1 AND sku='LAN-400' AND week_of='2026-01-12'"
        ).fetchone()
        assert unseen["action"] == "review_record" and unseen["priority"] is None
        assert (
            cur.execute(
                "SELECT max(consecutive_weeks) AS streak FROM reconciliation WHERE store_id=2 AND sku='TBL-200'"
            ).fetchone()["streak"]
            == 8
        )
