import pytest

from intrarag.domain.catalog import Column, Table
from intrarag.domain.errors import QueryRefused
from intrarag.infrastructure.sql_guard import SqlGlotGuard

ALLOWED = {
    "orders": Table("orders", "", 1, (Column("id", "int"), Column("customer_id", "int"))),
    "customers": Table("customers", "", 1, (Column("id", "int"), Column("name", "text"))),
}


def approve(sql):
    return SqlGlotGuard().approve(sql, ALLOWED, "shop")


@pytest.mark.parametrize(
    "sql",
    [
        "DELETE FROM orders",
        "UPDATE orders SET status = 'cancelled'",
        "DROP TABLE orders",
        "SELECT 1; DROP TABLE orders",
        "SELECT * FROM salaries",
        "SELECT * FROM orders WHERE id IN (SELECT employee_id FROM salaries)",
        "SELECT * FROM orders UNION SELECT * FROM salaries",
        "WITH salaries AS (SELECT * FROM salaries) SELECT * FROM salaries",
        "SELECT * FROM mysql.user",
        "SELECT * FROM information_schema.tables",
        "SELECT @@datadir",
        "SELECT stored_function(1) FROM orders",
        "SELECT SLEEP(100)",
        "SELECT LOAD_FILE('/etc/passwd')",
        "SELECT * FROM orders INTO OUTFILE '/tmp/x'",
        "SELECT * FROM orders FOR UPDATE",
        "SELECT * FROM (orders JOIN customers ON 1)",
        "not sql at all",
        "",
    ],
)
def test_anything_but_a_plain_read_is_refused(sql):
    with pytest.raises(QueryRefused):
        approve(sql)


def test_tables_are_narrowed_to_the_allowed_columns():
    runnable = approve("SELECT * FROM Orders AS o").runnable
    assert "(SELECT `id`, `customer_id` FROM `shop`.`orders`) AS `o`" in runnable


def test_sql_hidden_in_a_comment_is_dropped():
    assert "UNION" not in approve("SELECT id FROM orders /*! UNION SELECT 1 */").runnable


@pytest.mark.parametrize(("limit", "used"), [("", 50), ("LIMIT 5", 5), ("LIMIT 9999", 50)])
def test_rows_are_limited(limit, used):
    assert approve(f"SELECT id FROM orders {limit}").runnable.endswith(f"LIMIT {used}")
