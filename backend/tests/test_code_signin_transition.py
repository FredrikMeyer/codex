"""Retire code-based sign-in per account without invalidating sessions."""

from pathlib import Path

from app.main import create_app
from app.sqlite_storage import PasskeyCredential, SqliteStorage


def test_opt_in_requires_verified_alternatives_and_preserves_sessions(tmp_path: Path) -> None:
    data, db = tmp_path / "data.json", tmp_path / "data.db"
    app = create_app(data, db)
    with app.test_client() as client:
        code = client.post("/generate-code").get_json()["code"]
        other = client.post("/generate-code").get_json()["code"]
        token = client.post("/generate-token", json={"code": code}).get_json()["token"]
        headers = {"Authorization": f"Bearer {token}"}
        store = SqliteStorage(db)
        try:
            assert client.get("/code-signin", headers=headers).get_json()["enabled"] is True
            assert client.post("/code-signin/disable", headers=headers, json={"verification_token": token}).status_code == 403
            store.record_recovery_verification(code, "proof1")
            assert client.post("/code-signin/disable", headers=headers, json={"verification_token": "proof1"}).status_code == 409
            store.get_or_create_passkey_user_handle(code)
            store.add_passkey_credential(PasskeyCredential(credential_id=b"key", code=code, public_key=b"public", sign_count=0, created_at="2026-01-01"))
            store.record_recovery_verification(code, "enroll")
            batch = store.create_recovery_batch(code, "enroll")
            assert batch is not None and store.activate_recovery_batch(code, batch[0])
            store.record_recovery_verification(code, "proof2")
            assert client.post("/code-signin/disable", headers=headers, json={"verification_token": "proof2"}).status_code == 409
            assert store.redeem_recovery_code(batch[1][0], "client")[0] == "ok"
            store.record_recovery_verification(code, "proof3")
            assert client.post("/code-signin/disable", headers=headers, json={"verification_token": "proof3"}).status_code == 200
            assert client.get("/code-signin", headers=headers).get_json()["enabled"] is False
            assert client.post("/generate-token", json={"code": code}).status_code == 400
            assert client.post("/login", json={"code": code}).status_code == 400
            assert client.get("/code", headers=headers).get_json()["code"] == code
            assert client.post("/generate-token", json={"code": other}).status_code == 200
            assert store.redeem_recovery_code(batch[1][1], "client")[0] == "ok"
        finally:
            store.close()
    restarted = create_app(data, db)
    with restarted.test_client() as client:
        assert client.post("/generate-token", json={"code": code}).status_code == 400
        assert client.get("/code", headers=headers).status_code == 200
