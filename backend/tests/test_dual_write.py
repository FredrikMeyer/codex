"""
Tests that repositories dual-write to SQLite when a SqliteStorage is provided.

Each test uses a temporary JSON file and an in-memory SQLite database,
performing an operation via the repository and then asserting that
the same data is readable from SqliteStorage.
"""

from pathlib import Path

import pytest

from app.repository import CodeRepository, LogRepository
from app.sqlite_storage import SqliteStorage


@pytest.fixture()
def sqlite() -> SqliteStorage:
    return SqliteStorage(":memory:")


@pytest.fixture()
def code_repo(tmp_path: Path, sqlite: SqliteStorage) -> CodeRepository:
    return CodeRepository(tmp_path / "data.json", sqlite=sqlite)


@pytest.fixture()
def log_repo(tmp_path: Path, sqlite: SqliteStorage) -> LogRepository:
    return LogRepository(tmp_path / "data.json", sqlite=sqlite)


# --- CodeRepository dual-write ---

def test_create_code_writes_to_sqlite(code_repo: CodeRepository, sqlite: SqliteStorage) -> None:
    code_repo.create_code("ABC123")
    codes = sqlite.get_codes()
    assert len(codes) == 1
    assert codes[0]["code"] == "ABC123"


def test_record_login_writes_last_login_to_sqlite(code_repo: CodeRepository, sqlite: SqliteStorage) -> None:
    code_repo.create_code("ABC123")
    code_repo.record_login("ABC123")
    codes = sqlite.get_codes()
    assert codes[0]["last_login_at"] is not None


def test_generate_token_writes_token_to_sqlite(code_repo: CodeRepository, sqlite: SqliteStorage) -> None:
    code_repo.create_code("ABC123")
    token = code_repo.generate_token("ABC123")
    assert token is not None
    assert sqlite.get_code_for_hashed_token(token) == "ABC123"


def test_generate_token_issues_independent_tokens(code_repo: CodeRepository, sqlite: SqliteStorage) -> None:
    code_repo.create_code("ABC123")
    token1 = code_repo.generate_token("ABC123")
    token2 = code_repo.generate_token("ABC123")
    assert token1 is not None and token2 is not None
    assert token1 != token2
    assert sqlite.get_code_for_hashed_token(token1) == "ABC123"
    assert sqlite.get_code_for_hashed_token(token2) == "ABC123"


def test_repository_accepts_hashed_and_legacy_tokens(code_repo: CodeRepository, sqlite: SqliteStorage) -> None:
    code_repo.create_code("ABC123")
    legacy = code_repo.generate_token("ABC123")
    assert legacy is not None
    sqlite.add_hashed_token("ABC123", "new-device-token", "2026-01-01")
    for token in (legacy, "new-device-token"):
        assert code_repo.validate_token(token)
        assert code_repo.get_code_for_token(token) == "ABC123"
    assert not code_repo.validate_token("unknown")


def test_repository_rejects_conflicting_token_ownership(code_repo: CodeRepository, sqlite: SqliteStorage) -> None:
    code_repo.create_code("ABC123")
    code_repo.create_code("OTHER1")
    legacy = "legacy-token"
    sqlite.upsert_code({"code": "ABC123", "created_at": "2026-01-01", "token": legacy})
    sqlite.add_hashed_token("OTHER1", legacy, "2026-01-01")
    assert not code_repo.validate_token(legacy)
    assert code_repo.get_code_for_token(legacy) is None


# --- LogRepository dual-write ---

def _asthma_event(id: str = "evt-1") -> dict:
    return {
        "id": id,
        "date": "2026-04-01",
        "timestamp": "2026-04-01T10:00:00.000Z",
        "type": "spray",
        "count": 2,
        "preventive": False,
    }


def _ritalin_event(id: str = "rit-1") -> dict:
    return {
        "id": id,
        "date": "2026-04-01",
        "timestamp": "2026-04-01T08:00:00.000Z",
        "count": 1,
    }


def test_save_event_writes_to_sqlite(log_repo: LogRepository, sqlite: SqliteStorage) -> None:
    log_repo.save_event("ABC123", _asthma_event())
    events = sqlite.get_events("ABC123")
    assert len(events) == 1
    assert events[0]["id"] == "evt-1"


def test_save_event_duplicate_not_written_to_sqlite(log_repo: LogRepository, sqlite: SqliteStorage) -> None:
    log_repo.save_event("ABC123", _asthma_event())
    log_repo.save_event("ABC123", _asthma_event())
    assert len(sqlite.get_events("ABC123")) == 1


def test_save_events_batch_writes_to_sqlite(log_repo: LogRepository, sqlite: SqliteStorage) -> None:
    events = [_asthma_event("e1"), _asthma_event("e2")]
    log_repo.save_events_batch("ABC123", events)
    assert len(sqlite.get_events("ABC123")) == 2


def test_save_events_batch_skips_duplicates_in_sqlite(log_repo: LogRepository, sqlite: SqliteStorage) -> None:
    log_repo.save_events_batch("ABC123", [_asthma_event("e1")])
    log_repo.save_events_batch("ABC123", [_asthma_event("e1"), _asthma_event("e2")])
    assert len(sqlite.get_events("ABC123")) == 2


def test_save_ritalin_event_writes_to_sqlite(log_repo: LogRepository, sqlite: SqliteStorage) -> None:
    log_repo.save_ritalin_event("ABC123", _ritalin_event())
    events = sqlite.get_ritalin_events("ABC123")
    assert len(events) == 1
    assert events[0]["id"] == "rit-1"


def test_save_ritalin_event_duplicate_not_written_to_sqlite(log_repo: LogRepository, sqlite: SqliteStorage) -> None:
    log_repo.save_ritalin_event("ABC123", _ritalin_event())
    log_repo.save_ritalin_event("ABC123", _ritalin_event())
    assert len(sqlite.get_ritalin_events("ABC123")) == 1


def test_save_ritalin_events_batch_writes_to_sqlite(log_repo: LogRepository, sqlite: SqliteStorage) -> None:
    log_repo.save_ritalin_events_batch("ABC123", [_ritalin_event("r1"), _ritalin_event("r2")])
    assert len(sqlite.get_ritalin_events("ABC123")) == 2


def _work_event(id: str = "work-1") -> dict:
    return {
        "id": id,
        "date": "2026-12-01",
        "timestamp": "2026-12-01T17:00:00.000Z",
        "kind": "worked",
        "hours": 7.5,
    }


def test_save_work_event_writes_to_json_and_sqlite(log_repo: LogRepository, sqlite: SqliteStorage) -> None:
    log_repo.save_work_event("ABC123", _work_event())
    assert [e["id"] for e in sqlite.get_work_events("ABC123")] == ["work-1"]
    assert [e["id"] for e in log_repo.get_work_events("ABC123")] == ["work-1"]


def test_save_work_event_duplicate_not_written_to_sqlite(log_repo: LogRepository, sqlite: SqliteStorage) -> None:
    log_repo.save_work_event("ABC123", _work_event())
    log_repo.save_work_event("ABC123", _work_event())
    assert len(sqlite.get_work_events("ABC123")) == 1


def test_save_work_events_batch_writes_to_sqlite(log_repo: LogRepository, sqlite: SqliteStorage) -> None:
    saved = log_repo.save_work_events_batch("ABC123", [_work_event("w1"), _work_event("w2")])
    assert saved == 2
    assert len(sqlite.get_work_events("ABC123")) == 2


def test_save_work_events_batch_skips_duplicates_in_sqlite(log_repo: LogRepository, sqlite: SqliteStorage) -> None:
    log_repo.save_work_events_batch("ABC123", [_work_event("w1")])
    saved = log_repo.save_work_events_batch("ABC123", [_work_event("w1"), _work_event("w2")])
    assert saved == 1
    assert len(sqlite.get_work_events("ABC123")) == 2


def test_delete_work_events_removes_from_sqlite(log_repo: LogRepository, sqlite: SqliteStorage) -> None:
    log_repo.save_work_events_batch("ABC123", [_work_event("w1"), _work_event("w2")])
    log_repo.delete_work_events("ABC123", ["w1"])
    assert [e["id"] for e in sqlite.get_work_events("ABC123")] == ["w2"]


def test_work_events_work_without_sqlite(tmp_path: Path) -> None:
    repo = LogRepository(tmp_path / "data.json")
    repo.save_work_events_batch("ABC123", [_work_event("w1"), _work_event("w2")])
    repo.delete_work_events("ABC123", ["w1"])
    assert [e["id"] for e in repo.get_work_events("ABC123")] == ["w2"]
