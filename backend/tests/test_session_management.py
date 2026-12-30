"""Account-scoped passkey and session management."""

from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from app.main import create_app
from app.sqlite_storage import PasskeyCredential, SqliteStorage


def test_concurrent_removals_cannot_remove_last_passkey(tmp_path: Path) -> None:
    path = tmp_path / "concurrent.db"
    first = SqliteStorage(path)
    second = SqliteStorage(path)
    try:
        first.upsert_code({"code": "ABC123", "created_at": "2026-01-01"})
        first.get_or_create_passkey_user_handle("ABC123")
        for key in (b"one", b"two"):
            first.add_passkey_credential(
                PasskeyCredential(
                    credential_id=key,
                    code="ABC123",
                    public_key=b"public",
                    sign_count=0,
                    created_at="2026-01-01",
                )
            )
        first.record_recovery_verification("ABC123", "proof1")
        first.record_recovery_verification("ABC123", "proof2")
        with ThreadPoolExecutor(max_workers=2) as pool:
            futures = [
                pool.submit(first.remove_passkey, "ABC123", b"one", "proof1"),
                pool.submit(second.remove_passkey, "ABC123", b"two", "proof2"),
            ]
            assert sorted(future.result() for future in futures) == ["last", "ok"]
        assert len(first.list_passkey_credentials("ABC123")) == 1
    finally:
        first.close()
        second.close()


def test_last_passkey_requires_verified_recovery_with_unused_codes(
    tmp_path: Path,
) -> None:
    store = SqliteStorage(tmp_path / "data.db")
    try:
        store.upsert_code({"code": "ABC123", "created_at": "2026-01-01"})
        store.get_or_create_passkey_user_handle("ABC123")
        store.add_passkey_credential(
            PasskeyCredential(
                credential_id=b"key",
                code="ABC123",
                public_key=b"public",
                sign_count=0,
                created_at="2026-01-01",
            )
        )
        store.record_recovery_verification("ABC123", "proof")
        assert store.remove_passkey("ABC123", b"key", "proof") == "last"
        assert store.remove_passkey("ABC123", b"key", "proof") == "proof"
        store.record_recovery_verification("ABC123", "enroll")
        batch = store.create_recovery_batch("ABC123", "enroll")
        assert batch is not None and store.activate_recovery_batch("ABC123", batch[0])
        store.record_recovery_verification("ABC123", "proof2")
        assert store.remove_passkey("ABC123", b"key", "proof2") == "last"
        assert store.redeem_recovery_code(batch[1][0], "client")[0] == "ok"
        for value in batch[1][1:]:
            assert store.redeem_recovery_code(value, "client")[0] == "ok"
        store.record_recovery_verification("ABC123", "proof3")
        assert store.remove_passkey("ABC123", b"key", "proof3") == "last"
        store.record_recovery_verification("ABC123", "replacement")
        replacement = store.create_recovery_batch("ABC123", "replacement")
        assert replacement is not None and store.activate_recovery_batch(
            "ABC123", replacement[0]
        )
        assert store.redeem_recovery_code(replacement[1][0], "other-client")[0] == "ok"
        store.record_recovery_verification("ABC123", "proof4")
        assert store.remove_passkey("ABC123", b"key", "proof4") == "ok"
    finally:
        store.close()


def test_session_revocation_is_account_scoped_and_legacy_stays_revoked(
    tmp_path: Path,
) -> None:
    db = tmp_path / "data.db"
    app = create_app(db)
    with app.test_client() as client:
        first = client.post("/generate-code").get_json()["code"]
        second = client.post("/generate-code").get_json()["code"]
        token = client.post("/generate-token", json={"code": first}).get_json()["token"]
        other = client.post("/generate-token", json={"code": second}).get_json()[
            "token"
        ]
        headers = {"Authorization": f"Bearer {token}"}
        other_headers = {"Authorization": f"Bearer {other}"}
        store = SqliteStorage(db)
        try:
            store.upsert_code(
                {"code": first, "created_at": "2026-01-01", "token": "legacy-secret"}
            )
            store.add_hashed_token(first, "legacy-secret", "2026-01-01")
            response = client.get("/sessions", headers=headers)
            sessions = response.get_json()["sessions"]
            assert all(
                set(item) == {"id", "created_at", "current", "legacy"}
                for item in sessions
            )
            legacy = next(item for item in sessions if item["legacy"])
            assert client.get("/sessions").status_code == 401
            assert (
                client.get("/passkeys", headers=other_headers).get_json()["passkeys"]
                == []
            )
            assert (
                client.post(
                    "/sessions/revoke",
                    headers=headers,
                    json={"id": legacy["id"], "verification_token": token},
                ).status_code
                == 403
            )
            store.record_recovery_verification(second, "other-proof")
            assert (
                client.post(
                    "/sessions/revoke",
                    headers=other_headers,
                    json={"id": legacy["id"], "verification_token": "other-proof"},
                ).status_code
                == 404
            )
            store.record_recovery_verification(first, "proof")
            assert (
                client.post(
                    "/sessions/revoke",
                    headers=headers,
                    json={"id": legacy["id"], "verification_token": "proof"},
                ).status_code
                == 200
            )
            assert (
                client.get(
                    "/code", headers={"Authorization": "Bearer legacy-secret"}
                ).status_code
                == 401
            )
            assert client.get("/code", headers=headers).status_code == 200
        finally:
            store.close()
    restarted = create_app(db)
    with restarted.test_client() as client:
        assert (
            client.get(
                "/code", headers={"Authorization": "Bearer legacy-secret"}
            ).status_code
            == 401
        )
        assert client.get("/code", headers=headers).status_code == 200
