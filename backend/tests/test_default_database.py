"""SQLite is always the primary store; its location is the argument, then DB_FILE, then a default."""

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
def no_database_env(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.delenv("DB_FILE", raising=False)
    monkeypatch.chdir(tmp_path)


def test_database_defaults_to_backend_data_codex_db(tmp_path: Path) -> None:
    code = _generate_code(create_app())

    assert _stored_codes(tmp_path / "backend" / "data" / "codex.db") == [code]


def test_explicit_db_file_is_used(tmp_path: Path) -> None:
    code = _generate_code(create_app(tmp_path / "chosen.db"))

    assert _stored_codes(tmp_path / "chosen.db") == [code]
    assert not (tmp_path / "backend").exists()


def test_db_file_environment_variable_is_used(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("DB_FILE", str(tmp_path / "from-env.db"))

    code = _generate_code(create_app())

    assert _stored_codes(tmp_path / "from-env.db") == [code]
    assert not (tmp_path / "backend").exists()


def test_explicit_db_file_wins_over_the_environment_variable(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("DB_FILE", str(tmp_path / "from-env.db"))

    code = _generate_code(create_app(tmp_path / "chosen.db"))

    assert _stored_codes(tmp_path / "chosen.db") == [code]
    assert not (tmp_path / "from-env.db").exists()


def test_data_persists_across_restarts(tmp_path: Path) -> None:
    db_file = tmp_path / "data.db"
    code = _generate_code(create_app(db_file))

    with create_app(db_file).test_client() as client:
        token = client.post("/generate-token", json={"code": code}).get_json()["token"]
        assert (
            client.get(
                "/code", headers={"Authorization": f"Bearer {token}"}
            ).status_code
            == 200
        )
