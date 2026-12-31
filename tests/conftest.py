import json
from contextlib import contextmanager
from dataclasses import replace

import pytest
from cryptography.fernet import Fernet
from fastapi.testclient import TestClient
from qdrant_client import QdrantClient

from intrarag.composition import Container
from intrarag.domain.catalog import Column, PreviewPage, Table
from intrarag.domain.errors import DatabaseUnavailable, ModelUnavailable, QueryFailed
from intrarag.infrastructure.qdrant import QdrantPassageStore
from intrarag.infrastructure.settings import Settings

ADMIN = {"X-Admin-Key": "admin-key"}
LOGIN = {
    "host": "db",
    "port": 3306,
    "user": "reader",
    "password": "hunter2",
    "database": "shop",
}
SHOP = {
    "employees": Table("employees", "", 2, (Column("name", "varchar(9)"), Column("salary", "int"))),
    "orders": Table("orders", "", 3, (Column("id", "int"), Column("status", "varchar(9)"))),
}


class FakeOllama:
    """Answers from a script and remembers what it was asked."""

    def __init__(self):
        self.route = "files"
        self.sql = ["SELECT COUNT(id) AS n FROM orders"]
        self.answers = ["an answer"]
        self.prompts: list[str] = []
        self.down = False

    def embed_chunks(self, texts):
        return [self.embed_question(text) for text in texts]

    def embed_question(self, text):
        if self.down:
            raise ModelUnavailable("Ollama is not responding.")
        return [1.0, len(text) % 7, 1.0]

    def write(self, rules, prompt):
        self.prompts.append(prompt)
        return self.answers.pop(0) if len(self.answers) > 1 else self.answers[0]

    def fill_in(self, rules, prompt, fields):
        self.prompts.append(rules + prompt)
        if "route" in fields:
            return {"route": self.route}
        return {"sql": self.sql.pop(0) if len(self.sql) > 1 else self.sql[0]}

    def is_online(self):
        return not self.down


class FakeDatabases:
    """A shop database that accepts one password."""

    def __init__(self):
        self.opened = []
        self.ran = []
        self.failures = 0

    @contextmanager
    def open(self, connection):
        self.opened.append(connection)
        if connection.password != LOGIN["password"]:
            raise DatabaseUnavailable("The username or password is wrong.")
        yield self

    def database_names(self, connection):
        with self.open(connection):
            return ["shop", "blog"]

    def catalog(self):
        return SHOP

    def can_write(self):
        return False

    def preview(self, table, page):
        return PreviewPage([["1", None]], more=False)

    def run(self, query):
        self.ran.append(query.runnable)
        if self.failures:
            self.failures -= 1
            raise QueryFailed("(1054, \"Unknown column 'x'\")")
        return [{"n": 22}]


@pytest.fixture
def settings(tmp_path):
    env = {
        "ADMIN_KEY": "admin-key",
        "SECRET_KEY": Fernet.generate_key().decode(),
        "ALLOWED_HOSTS": "testserver",
    }
    uploads = tmp_path / "uploads"
    uploads.mkdir()
    return replace(Settings.from_env(env), data_folder=tmp_path / "data", uploads_folder=uploads)


@pytest.fixture
def container(settings):
    """The real application, with stand-ins only for the three outside services."""
    container = Container(settings)
    container.ollama = FakeOllama()
    container.databases = FakeDatabases()
    container.store = QdrantPassageStore(QdrantClient(":memory:"))
    return container


@pytest.fixture
def web(container):
    return TestClient(container.service())


@pytest.fixture
def new_client(web):
    def create(name="Acme"):
        return web.post("/admin/api/clients", json={"name": name}, headers=ADMIN).json()

    return create


@pytest.fixture
def saved_text(settings):
    """What is on disk about the clients."""
    return lambda: json.dumps(json.loads((settings.data_folder / "clients.json").read_text()))
