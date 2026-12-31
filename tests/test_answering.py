import pytest

from intrarag.application import prompts
from intrarag.application.answering import KnowledgeScope
from intrarag.domain.answers import Source
from intrarag.domain.clients import DatabaseConnection

from .conftest import LOGIN

SCOPE = KnowledgeScope("docs", DatabaseConnection(**LOGIN), {"orders": ("id",)})


@pytest.fixture
def ask(container, tmp_path):
    (tmp_path / "cv.txt").write_text("Mahmood Ali, developer")
    container.documents.add("docs", tmp_path / "cv.txt")
    return lambda question, scope=SCOPE: container.answerer.answer(question, scope)


def test_router_sees_passages_and_only_allowed_columns(ask, container):
    ask("Who is Mahmood?")
    router_prompt = container.ollama.prompts[0]
    assert "Mahmood Ali, developer" in router_prompt
    assert "salary" not in router_prompt
    assert "status" not in router_prompt


def test_database_answer_is_kept(ask, container):
    container.ollama.route = "database"
    answer = ask("How many orders?")
    assert (answer.source, answer.passages, answer.result.rows) == (
        Source.DATABASE,
        (),
        [{"n": 22}],
    )


def test_wrong_route_falls_back_to_the_files(ask, container):
    container.ollama.route = "database"
    container.ollama.answers = ["I could not find it, sorry.", "He is a developer."]
    answer = ask("Who is Mahmood?")
    assert (answer.text, answer.source, answer.result) == ("He is a developer.", Source.FILES, None)


def test_failed_query_is_repaired_once(ask, container):
    container.ollama.route = "database"
    container.databases.failures = 1
    assert ask("How many orders?").result.rows == [{"n": 22}]
    assert "Unknown column 'x'" in container.ollama.prompts[2]

    container.databases.ran.clear()
    container.databases.failures = 2
    container.ollama.answers = [prompts.NOT_FOUND]
    assert ask("How many orders?").text == prompts.REFUSED
    assert len(container.databases.ran) == 2


def test_refused_query_never_reaches_the_database(ask, container):
    container.ollama.route = "database"
    container.ollama.sql = ["DELETE FROM orders"]
    container.ollama.answers = [prompts.NOT_FOUND]
    assert ask("Delete all orders").text == prompts.REFUSED
    assert container.databases.ran == []


def test_no_allowed_column_means_files_only(ask, container):
    answer = ask("How many orders?", KnowledgeScope("docs", SCOPE.connection, {}))
    assert answer.source is Source.FILES
    assert container.databases.opened == []
