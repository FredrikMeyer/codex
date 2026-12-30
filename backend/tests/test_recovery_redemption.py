"""Recovery codes are single-use across workers and survive restarts."""

import concurrent.futures
import hashlib
import sqlite3
from pathlib import Path

import pytest

from app.main import create_app
from app.sqlite_storage import SqliteStorage


def prepare(db: Path) -> tuple[SqliteStorage, str, list[str]]:
    store = SqliteStorage(db)
    store.upsert_code({"code": "ABC123", "created_at": "2026-01-01"})
    store.record_recovery_verification("ABC123", "proof")
    batch = store.create_recovery_batch("ABC123", "proof")
    assert batch is not None
    return store, batch[0], batch[1]


def test_redeem_is_atomic_across_connections_and_survives_restart(
    tmp_path: Path,
) -> None:
    db = tmp_path / "data.db"
    first, batch, codes = prepare(db)
    second = SqliteStorage(db)
    try:
        assert first.redeem_recovery_code(codes[0], "pending") == ("invalid", None)
        assert first.activate_recovery_batch("ABC123", batch)
        with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
            results = list(
                pool.map(
                    lambda item: item[0].redeem_recovery_code(codes[0], item[1]),
                    [(first, "one"), (second, "two")],
                )
            )
        assert sorted(result[0] for result in results) == ["invalid", "ok"]
        token = next(token for status, token in results if status == "ok")
        assert token is not None and second.get_code_for_hashed_token(token) == "ABC123"
    finally:
        first.close()
        second.close()
    reopened = SqliteStorage(db)
    try:
        assert reopened.redeem_recovery_code(codes[0], "three") == ("invalid", None)
        assert reopened.get_code_for_hashed_token(token) == "ABC123"
    finally:
        reopened.close()


def test_failed_token_insert_rolls_back_code_consumption(tmp_path: Path) -> None:
    db = tmp_path / "data.db"
    store, batch, codes = prepare(db)
    assert store.activate_recovery_batch("ABC123", batch)
    with sqlite3.connect(db) as conn:
        conn.execute(
            "CREATE TRIGGER fail_token BEFORE INSERT ON auth_tokens BEGIN SELECT RAISE(ABORT, 'failure'); END"
        )
    try:
        with pytest.raises(sqlite3.IntegrityError):
            store.redeem_recovery_code(codes[0], "client")
        with sqlite3.connect(db) as conn:
            conn.execute("DROP TRIGGER fail_token")
        assert store.redeem_recovery_code(codes[0], "client")[0] == "ok"
    finally:
        store.close()


def test_rate_limit_is_shared_and_persistent(tmp_path: Path) -> None:
    db = tmp_path / "data.db"
    first = SqliteStorage(db)
    second = SqliteStorage(db)
    try:
        for index in range(10):
            assert (first if index % 2 else second).redeem_recovery_code(
                "invalid", "address"
            )[0] == "invalid"
    finally:
        first.close()
        second.close()
    reopened = SqliteStorage(db)
    try:
        assert reopened.redeem_recovery_code("invalid", "address")[0] == "limited"
        assert reopened.redeem_recovery_code("invalid", "other")[0] == "invalid"
        with sqlite3.connect(db) as conn:
            conn.execute(
                "UPDATE recovery_attempts_v1 SET window_start = 0 WHERE source_hash = ?",
                (hashlib.sha256(b"address").hexdigest(),),
            )
        assert reopened.redeem_recovery_code("invalid", "address")[0] == "invalid"
    finally:
        reopened.close()


def test_redemption_endpoint_issues_authenticated_token(tmp_path: Path) -> None:
    db = tmp_path / "data.db"
    store, batch, codes = prepare(db)
    assert store.activate_recovery_batch("ABC123", batch)
    store.close()
    app = create_app(db)
    with app.test_client() as client:
        response = client.post(
            "/recovery-codes/redeem", json={"code": codes[0].upper()}
        )
        assert (
            response.status_code == 200
            and response.headers["Cache-Control"] == "no-store"
        )
        token = response.get_json()["token"]
        assert (
            client.get(
                "/code", headers={"Authorization": f"Bearer {token}"}
            ).get_json()["code"]
            == "ABC123"
        )
        assert (
            client.post("/recovery-codes/redeem", json={"code": codes[0]}).status_code
            == 400
        )
