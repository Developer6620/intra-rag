import pytest

from .conftest import ADMIN, LOGIN


def connect(web, client, **changes):
    path = f"/admin/api/clients/{client['id']}/connection"
    return web.post(path, json={**LOGIN, **changes}, headers=ADMIN)


def ask(web, client, message="hi"):
    return web.post(f"/c/{client['link_token']}/chat", json={"message": message})


def upload(web, client, name, content=b"some text"):
    return web.put(
        f"/admin/api/clients/{client['id']}/files/{name}", content=content, headers=ADMIN
    )


def test_each_client_only_reaches_its_own_files(web, new_client):
    acme, other = new_client("Acme"), new_client("Other")
    upload(web, acme, "policy.txt")
    assert ask(web, acme).json()["files"] == ["policy.txt"]
    by_key = web.post("/v1/chat", json={"message": "hi"}, headers={"X-API-Key": other["api_key"]})
    assert by_key.json()["files"] == []


def test_reply_never_contains_sql_or_rows(web, new_client):
    assert set(ask(web, new_client()).json()) == {"answer", "source", "files"}


def test_turned_off_and_renewed_links_stop_working(web, new_client):
    client = new_client()
    path = f"/admin/api/clients/{client['id']}"
    web.patch(path, json={"active": False}, headers=ADMIN)
    assert web.get(f"/c/{client['link_token']}").status_code == 404
    renewed = web.patch(path, json={"active": True, "new_link": True}, headers=ADMIN).json()
    assert web.get(f"/c/{client['link_token']}").status_code == 404
    assert web.get(f"/c/{renewed['link_token']}").status_code == 200


def test_eleventh_question_in_a_minute_is_refused(web, new_client):
    client = new_client()
    assert [ask(web, client).status_code for _ in range(11)][-2:] == [200, 429]


def test_empty_password_reuses_the_saved_one_only_for_the_same_login(web, new_client, container):
    client = new_client()
    assert connect(web, client).status_code == 200
    assert connect(web, client, password="").status_code == 200
    assert connect(web, client, password="", host="elsewhere").status_code == 400
    assert [c.password for c in container.databases.opened] == ["hunter2", "hunter2", ""]


def test_another_database_starts_with_nothing_allowed(web, new_client):
    client = new_client()
    connect(web, client)
    path = f"/admin/api/clients/{client['id']}/access"
    wanted = {"access": {"orders": ["status", "id", "nope"], "nope": ["id"]}}
    assert web.put(path, json=wanted, headers=ADMIN).json()["access"] == {
        "orders": ["id", "status"]
    }
    assert connect(web, client).json()["access"] == {"orders": ["id", "status"]}
    assert connect(web, client, database="blog").json()["access"] == {}


def test_without_a_database_name_the_choices_come_back(web, new_client):
    assert connect(web, new_client(), database="").json() == {"choose": ["shop", "blog"]}


@pytest.mark.parametrize(
    ("name", "content", "status"),
    [("a.txt", b"text", 200), ("a.txt", b"", 400), ("a.pdf", b"nope", 503), ("a.exe", b"x", 400)],
)
def test_uploads(web, new_client, settings, name, content, status):
    client = new_client()
    assert upload(web, client, name, content).status_code == status
    folder = settings.data_folder / "files" / client["id"]
    kept = [p.name for p in folder.rglob("*") if p.is_file()] if folder.exists() else []
    assert kept == ([name] if status == 200 else [])


def test_deleting_a_client_removes_everything(web, new_client, container, settings):
    client = new_client()
    upload(web, client, "a.txt")
    web.delete(f"/admin/api/clients/{client['id']}", headers=ADMIN)
    assert not container.store.has(f"client_{client['id']}")
    assert not (settings.data_folder / "files" / client["id"]).exists()
    assert web.get("/admin/api/clients", headers=ADMIN).json() == []
