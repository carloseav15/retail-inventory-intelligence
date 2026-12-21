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
