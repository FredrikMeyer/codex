"""Tests for the authenticated /status endpoint."""

from datetime import UTC, datetime
from pathlib import Path

import pytest
from flask.testing import FlaskClient

from app.backup import snapshot_path
from app.main import create_app


def _client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, **env: str) -> FlaskClient:
    monkeypatch.delenv("BACKUP_DIR", raising=False)
    monkeypatch.delenv("PRODUCTION", raising=False)
    for key, value in env.items():
        monkeypatch.setenv(key, value)
    app = create_app(tmp_path / "data.db")
    app.config["TESTING"] = True
    return app.test_client()


def _auth(client: FlaskClient) -> dict[str, str]:
    code = client.post("/generate-code").get_json()["code"]
    token = client.post("/generate-token", json={"code": code}).get_json()["token"]
    return {"Authorization": f"Bearer {token}"}


@pytest.fixture()
def backup_dir(tmp_path: Path) -> Path:
    return tmp_path / "backups"


def test_status_requires_a_token(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    client = _client(tmp_path, monkeypatch)

    assert client.get("/status").status_code == 401


def test_status_is_ok_without_backup_dir_outside_production(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    client = _client(tmp_path, monkeypatch)

    response = client.get("/status", headers=_auth(client))

    assert response.get_json() == {"ok": True, "problems": []}


def test_status_flags_missing_backup_dir_in_production(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    client = _client(tmp_path, monkeypatch, PRODUCTION="true")

    response = client.get("/status", headers=_auth(client))

    assert response.get_json() == {
        "ok": False,
        "problems": [
            {
                "code": "backup_not_configured",
                "message": "Database backups are not configured",
            }
        ],
    }


def test_status_is_ok_when_a_recent_snapshot_exists(
    tmp_path: Path, backup_dir: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    client = _client(tmp_path, monkeypatch, BACKUP_DIR=str(backup_dir))
    client.application.extensions["backup_scheduler"].stop()
    backup_dir.mkdir(exist_ok=True)
    snapshot_path(backup_dir, datetime.now(UTC).date()).write_text("")

    response = client.get("/status", headers=_auth(client))

    assert response.get_json() == {"ok": True, "problems": []}


def test_status_flags_when_no_snapshot_exists(
    tmp_path: Path, backup_dir: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    client = _client(tmp_path, monkeypatch, BACKUP_DIR=str(backup_dir))
    scheduler = client.application.extensions["backup_scheduler"]
    scheduler.stop()
    for leftover in backup_dir.glob("codex-*.db"):
        leftover.unlink()

    body = client.get("/status", headers=_auth(client)).get_json()

    assert body["ok"] is False
    assert [problem["code"] for problem in body["problems"]] == ["backup_missing"]
