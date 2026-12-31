from datetime import date

import pytest

from intrarag.application.prompts import date_hints
from intrarag.domain.catalog import Column, ColumnReference, Table, describe, permitted
from intrarag.domain.documents import safe_file_name, split_into_chunks
from intrarag.domain.errors import InvalidInput
from intrarag.domain.rate_limit import SlidingWindowLimit


def test_chunks_overlap_and_lose_nothing():
    words = [str(n) for n in range(700)]
    chunks = [chunk.split() for chunk in split_into_chunks(" ".join(words))]
    assert [len(chunk) for chunk in chunks] == [300, 300, 180]
    assert chunks[0][-40:] == chunks[1][:40]
    assert chunks[-1][-1] == "699"


def test_text_that_fits_exactly_is_one_chunk():
    assert len(list(split_into_chunks("word " * 300))) == 1


@pytest.mark.parametrize(
    ("given", "stored"),
    [("a.txt", "a.txt"), ("../../etc/a.txt", "a.txt"), ("..\\..\\a.PDF", "a.PDF")],
)
def test_file_names_lose_their_path(given, stored):
    assert safe_file_name(given) == stored


@pytest.mark.parametrize(
    "name", ["a.exe", ".env.txt", "a:b.txt", "a\n.txt", "a" * 150 + ".txt", ""]
)
def test_unsafe_file_names_are_refused(name):
    with pytest.raises(InvalidInput):
        safe_file_name(name)


def test_hidden_columns_are_not_described():
    orders = Table(
        "orders",
        "Sales",
        1,
        (
            Column("id", "int"),
            Column("customer_id", "int", refers_to=ColumnReference("customers", "id")),
            Column("card", "text", "Card number"),
        ),
    )
    customers = Table("customers", "", 1, (Column("id", "int"), Column("name", "text")))
    catalog = {"orders": orders, "customers": customers}

    joined = describe(permitted(catalog, {"orders": ("customer_id",), "customers": ("id",)}))
    assert "customer_id int -> customers.id" in joined
    assert "card" not in joined.lower()

    alone = describe(permitted(catalog, {"orders": ("customer_id",)}))
    assert "customers" not in alone


@pytest.mark.parametrize(
    ("table", "column", "private"),
    [("users", "password_hash", True), ("salaries", "monthly_pkr", True), ("orders", "id", False)],
)
def test_private_looking_columns_are_marked(table, column, private):
    assert Table(table, "", 1).looks_private(Column(column, "text")) is private


def test_last_month_across_new_year():
    hints = date_hints(date(2027, 1, 15))
    assert "Last month: >= '2026-12-01' and < '2027-01-01'" in hints


def test_limit_frees_up_and_forgets_old_keys():
    now = [0.0]
    limit = SlidingWindowLimit(2, seconds=60, clock=lambda: now[0])
    assert [limit.try_acquire("a") for _ in range(3)] == [True, True, False]
    assert limit.try_acquire("b")
    now[0] = 61
    assert limit.try_acquire("a")
    assert set(limit._events) == {"a"}
