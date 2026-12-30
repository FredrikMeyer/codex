"""Retire code-based sign-in per account without invalidating sessions."""

import sys
from pathlib import Path

from app import code_signin_admin
from app.main import create_app
from app.sqlite_storage import PasskeyCredential, SqliteStorage


def test_admin_command_enables_existing_account(
    tmp_path: Path, monkeypatch, capsys
) -> None:
    db = tmp_path / "data.db"
    store = SqliteStorage(db)
    store.upsert_code({"code": "ABC123", "created_at": "2026-01-01"})
    store.close()
    monkeypatch.setattr(sys, "argv", ["code_signin_admin", "enable", "--db", str(db)])
    monkeypatch.setattr(code_signin_admin, "getpass", lambda _: "ABC123")
    code_signin_admin.main()
    assert "enabled" in capsys.readouterr().out


def test_opt_in_requires_verified_alternatives_and_preserves_sessions(
    tmp_path: Path,
) -> None:
    db = tmp_path / "data.db"
    app = create_app(db)
    with app.test_client() as client:
        code = client.post("/generate-code").get_json()["code"]
        other = client.post("/generate-code").get_json()["code"]
        token = client.post("/generate-token", json={"code": code}).get_json()["token"]
        headers = {"Authorization": f"Bearer {token}"}
        store = SqliteStorage(db)
        try:
            assert (
                client.get("/code-signin", headers=headers).get_json()["enabled"]
                is True
            )
            assert (
                client.post(
                    "/code-signin/disable", headers=headers, json={}
                ).status_code
                == 404
            )
            assert (
                client.post("/code-signin/enable", headers=headers, json={}).status_code
                == 404
            )
            assert store.admin_set_code_signin("MISSING", enabled=False) == "missing"
            assert store.admin_set_code_signin(code, enabled=False) == "alternatives"
            store.get_or_create_passkey_user_handle(code)
            store.add_passkey_credential(
                PasskeyCredential(
                    credential_id=b"key",
                    code=code,
                    public_key=b"public",
                    sign_count=0,
                    created_at="2026-01-01",
                )
            )
            store.record_recovery_verification(code, "enroll")
            batch = store.create_recovery_batch(code, "enroll")
            assert batch is not None and store.activate_recovery_batch(code, batch[0])
            assert store.admin_set_code_signin(code, enabled=False) == "alternatives"
            assert store.redeem_recovery_code(batch[1][0], "client")[0] == "ok"
            assert store.admin_set_code_signin(code, enabled=False) == "ok"
            assert (
                client.get("/code-signin", headers=headers).get_json()["enabled"]
                is False
            )
            assert (
                client.post("/generate-token", json={"code": code}).status_code == 400
            )
            assert client.post("/login", json={"code": code}).status_code == 400
            assert client.get("/code", headers=headers).get_json()["code"] == code
            assert (
                client.post("/generate-token", json={"code": other}).status_code == 200
            )
            assert store.redeem_recovery_code(batch[1][1], "client")[0] == "ok"
            assert store.admin_set_code_signin(code, enabled=True) == "ok"
            assert (
                client.post("/generate-token", json={"code": code}).status_code == 200
            )
            assert client.post("/login", json={"code": code}).status_code == 200
            assert store.admin_set_code_signin(code, enabled=False) == "ok"
        finally:
            store.close()
    restarted = create_app(db)
    with restarted.test_client() as client:
        assert client.post("/generate-token", json={"code": code}).status_code == 400
        assert client.get("/code", headers=headers).status_code == 200
        store = SqliteStorage(db)
        try:
            assert store.admin_set_code_signin(code, enabled=True) == "ok"
        finally:
            store.close()
    again = create_app(db)
    with again.test_client() as client:
        assert client.post("/generate-token", json={"code": code}).status_code == 200
