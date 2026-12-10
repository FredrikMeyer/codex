from pathlib import Path

import pytest

from app.main import create_app
from app.sqlite_storage import SqliteStorage


@pytest.fixture()
def client(tmp_path: Path):
    data_file = tmp_path / "data.json"
    app = create_app(data_file)
    app.config["TESTING"] = True
    with app.test_client() as client:
        yield client, data_file


def _stored_codes(data_file: Path):
    storage = SqliteStorage(data_file.with_suffix(".db"))
    try:
        return storage.get_codes()
    finally:
        storage.close()


def test_generate_code_creates_and_persists_code(client):
    test_client, data_file = client
    response = test_client.post("/generate-code")

    assert response.status_code == 200
    body = response.get_json()
    assert "code" in body
    assert len(body["code"]) == 6

    assert any(entry["code"] == body["code"] for entry in _stored_codes(data_file))


def test_login_accepts_valid_code_and_rejects_invalid(client):
    test_client, data_file = client
    generated = test_client.post("/generate-code").get_json()["code"]

    ok_response = test_client.post("/login", json={"code": generated})
    assert ok_response.status_code == 200
    (entry,) = _stored_codes(data_file)
    assert entry["last_login_at"] is not None

    bad_response = test_client.post("/login", json={"code": "ZZZZ"})
    assert bad_response.status_code == 400


def test_health_endpoint_returns_ok(client):
    test_client, _ = client
    response = test_client.get("/health")

    assert response.status_code == 200
    body = response.get_json()
    assert body["status"] == "ok"
    assert "version" in body
