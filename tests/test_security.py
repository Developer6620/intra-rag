"""One group per OWASP Top 10 (2025) risk that applies here."""

import base64
import hashlib
import json
import logging
import re

import pytest
from cryptography.fernet import Fernet
from fastapi.testclient import TestClient

from intrarag.composition import Container
from intrarag.domain.errors import SecretKeyMismatch
from intrarag.infrastructure.client_storage import JsonClientRepository, SecretBox
from intrarag.infrastructure.settings import Settings
from intrarag.web.admin_routes import admin_router

from .conftest import ADMIN, LOGIN

# A01 Broken access control


def test_every_admin_route_needs_the_key(web):
    routes = [
        (method, re.sub(r"{\w+}", "x", route.path))
        for route in admin_router(admin=None, admin_key="", admin_name="").routes
        for method in route.methods
    ]
    assert len(routes) == 12
    for method, path in routes:
        # A new address each time, or the limit on wrong keys would answer first
        caller = TestClient(web.app, client=(path + method, 1))
        assert caller.request(method, path).status_code == 401, path


def test_a_client_key_does_not_open_the_dashboard(web, new_client):
    headers = {"X-Admin-Key": new_client()["api_key"]}
    assert web.get("/admin/api/clients", headers=headers).status_code == 401


def test_another_host_name_is_refused(web):
    assert web.get("/health", headers={"Host": "evil.example"}).status_code == 400


# A02 Security misconfiguration


def test_the_service_stays_closed_without_keys(tmp_path):
    web = TestClient(Container(Settings.from_env({"ALLOWED_HOSTS": "testserver"})).service())
    assert web.get("/health").status_code == 200
    assert web.get("/admin/api/clients", headers={"X-Admin-Key": ""}).status_code == 503


@pytest.mark.parametrize("page", ["admin", "chat"])
def test_only_the_script_of_the_page_may_run(web, new_client, page):
    reply = web.get("/admin" if page == "admin" else f"/c/{new_client()['link_token']}")
    script = re.search(r"<script>(.*?)</script>", reply.text, re.DOTALL)[1]
    digest = base64.b64encode(hashlib.sha256(script.encode()).digest()).decode()
    policy = reply.headers["content-security-policy"]
    assert f"script-src 'sha256-{digest}';" in policy
    assert ("frame-ancestors 'none'" in policy) is (page == "admin")


def test_a_password_has_no_default():
    assert Settings.from_env({}).local_database is None


# A04 Cryptographic failures


def test_secrets_on_disk_are_encrypted(web, new_client, saved_text):
    client = new_client()
    reply = web.post(f"/admin/api/clients/{client['id']}/connection", json=LOGIN, headers=ADMIN)
    assert "password" not in reply.json()["connection"]
    for secret in (LOGIN["password"], client["api_key"], client["link_token"]):
        assert secret not in saved_text()


def test_clients_saved_by_the_original_project_can_be_read(tmp_path):
    box = SecretBox(Fernet.generate_key().decode())
    old = {
        "id": "ab12",
        "name": "Acme",
        "active": True,
        "link_token": "plain-link",
        "api_key": "plain-key",
        "connection": {**LOGIN, "password": box.lock("hunter2")},
        "access": {"orders": ["id"]},
    }
    (tmp_path / "clients.json").write_text(json.dumps({"ab12": old}))
    clients = JsonClientRepository(tmp_path, box)
    assert clients.get("ab12").link_token == "plain-link"
    assert clients.get("ab12").connection.password == "hunter2"
    clients.update("ab12", lambda client: client)
    assert "plain-link" not in (tmp_path / "clients.json").read_text()


def test_a_different_secret_key_is_explained(tmp_path):
    locked = SecretBox(Fernet.generate_key().decode()).lock("x")
    with pytest.raises(SecretKeyMismatch):
        SecretBox(Fernet.generate_key().decode()).unlock(locked)


# A06 Insecure design


def test_a_huge_body_is_not_read(web):
    reply = web.post("/v1/chat", content=b"x" * (1024 * 1024 + 1))
    assert reply.status_code == 413


# A07 Authentication failures


@pytest.mark.parametrize(
    ("method", "path", "header"),
    [("GET", "/admin/api/me", "X-Admin-Key"), ("POST", "/v1/chat", "X-API-Key")],
)
def test_guessing_keys_is_slowed_down(web, method, path, header):
    codes = [
        web.request(method, path, headers={header: "guess"}, json={"message": "hi"}).status_code
        for _ in range(11)
    ]
    assert codes == [401] * 10 + [429]


# A09 Logging


def test_events_are_logged_without_secrets(web, new_client, caplog):
    caplog.set_level(logging.INFO)
    client = new_client("Very Private Ltd")
    web.post(f"/admin/api/clients/{client['id']}/connection", json=LOGIN, headers=ADMIN)
    web.get("/admin/api/me", headers={"X-Admin-Key": "wrong-guess"})
    web.post(f"/c/{client['link_token']}/chat", json={"message": "my private question"})
    logged = "\n".join(r.getMessage() for r in caplog.records if r.name.startswith("intrarag"))
    assert "client created" in logged
    assert "wrong key" in logged
    for private in (
        "Very Private Ltd", "wrong-guess", "my private question", LOGIN["password"],
        client["api_key"], client["link_token"], ADMIN["X-Admin-Key"],
    ):  # fmt: skip
        assert private not in logged


# A10 Mishandling of exceptional conditions


def test_a_failure_tells_a_client_nothing(web, new_client, container):
    client = new_client()

    def fail(*_):
        raise RuntimeError("/srv/secret/path")

    container.answerer.answer = fail
    reply = web.post(f"/c/{client['link_token']}/chat", json={"message": "hi"})
    assert reply.status_code == 503
    assert reply.json() == {"detail": "The assistant is not available right now."}


def test_a_rejected_request_does_not_repeat_the_password(web, new_client):
    path = f"/admin/api/clients/{new_client()['id']}/connection"
    reply = web.post(path, json={**LOGIN, "port": 0, "password": "x" * 600}, headers=ADMIN)
    assert reply.status_code == 422
    assert "xxx" not in reply.text
