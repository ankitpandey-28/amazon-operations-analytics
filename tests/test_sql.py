"""SQL library checks. Database tests are skipped when the database is not running."""
import numpy as np
import pytest

from src.analytics.sql_runner import parse_queries


@pytest.fixture(scope="module")
def query():
    from src.common import db
    try:
        db.connect().close()
    except Exception as error:
        pytest.skip(f"database not available: {error}")
    return db.query


@pytest.fixture(scope="module")
def sql():
    return {q["id"]: q["sql"] for q in parse_queries()}


def test_library_is_complete():
    queries = parse_queries()
    assert len(queries) >= 25 and len({q["id"] for q in queries}) == len(queries)
    text = " ".join(q["sql"].upper() for q in queries)
    for feature in ("INNER JOIN", "LEFT JOIN", "GROUP BY", "HAVING", "CASE WHEN", "WITH ", "OVER (", " RANK()", "DENSE_RANK()", "LAG(", "DATE_TRUNC"):
        assert feature in text, feature


def test_every_query_returns_rows(query, sql):
    for key, text in sql.items():
        assert len(query(text)) > 0, key


def test_sql_and_pandas_agree_on_orders_and_revenue(query, sql, weekly):
    result = query(sql["Q21"]).sort_values("order_week")
    assert result["orders"].tolist() == weekly["orders"].tolist()
    assert np.allclose(result["revenue"].astype(float), weekly["revenue"], atol=1)


def test_sql_and_pandas_agree_on_on_time_rate(query, sql, weekly):
    result = query(sql["Q23"]).sort_values("due_week")
    assert result["due"].tolist() == weekly["due"].tolist()
    assert result["on_time"].tolist() == weekly["on_time"].tolist()


def test_sql_and_pandas_agree_on_backlog(query, sql, weekly):
    assert query(sql["Q15"])["backlog_orders"].tolist() == weekly["backlog_orders"].tail(12).tolist()


def test_no_active_order_lacks_a_shipment(query, sql):
    assert query(sql["Q04"])["is_cancelled"].tolist() == [1]


def test_foreign_keys_are_enforced(query):
    import psycopg
    from src.common import db
    with pytest.raises(psycopg.errors.ForeignKeyViolation), db.connect() as con:
        con.execute("UPDATE ops.orders SET product_id = 'P9999' WHERE order_id = (SELECT min(order_id) FROM ops.orders)")
