"""SQLite is always the primary store; with no database configured it sits beside the data file."""

from pathlib import Path

import pytest

from app.main import create_app
from app.sqlite_storage import SqliteStorage


def _generate_code(app) -> str:
    with app.test_client() as client:
        return client.post("/generate-code").get_json()["code"]


def _stored_codes(db_file: Path) -> list[str]:
    storage = SqliteStorage(db_file)
    try:
        return [entry["code"] for entry in storage.get_codes()]
    finally:
        storage.close()


@pytest.fixture(autouse=True)
def no_database_env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("DB_FILE", raising=False)


def test_database_defaults_to_a_file_beside_the_data_file(tmp_path: Path) -> None:
    app = create_app(tmp_path / "data.json")

    code = _generate_code(app)

    assert _stored_codes(tmp_path / "data.db") == [code]


def test_explicit_db_file_wins_over_the_derived_one(tmp_path: Path) -> None:
    app = create_app(tmp_path / "data.json", tmp_path / "chosen.db")

    code = _generate_code(app)

    assert _stored_codes(tmp_path / "chosen.db") == [code]
    assert not (tmp_path / "data.db").exists()


def test_db_file_environment_variable_wins_over_the_derived_one(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("DB_FILE", str(tmp_path / "from-env.db"))
    app = create_app(tmp_path / "data.json")

    code = _generate_code(app)

    assert _stored_codes(tmp_path / "from-env.db") == [code]
    assert not (tmp_path / "data.db").exists()


def test_data_persists_across_restarts_without_an_explicit_database(tmp_path: Path) -> None:
    data_file = tmp_path / "data.json"
    code = _generate_code(create_app(data_file))

    with create_app(data_file).test_client() as client:
        token = client.post("/generate-token", json={"code": code}).get_json()["token"]
        assert client.get("/code", headers={"Authorization": f"Bearer {token}"}).status_code == 200
