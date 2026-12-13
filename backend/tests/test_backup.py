"""Tests for daily SQLite snapshots."""

import fcntl
import sqlite3
from datetime import date
from pathlib import Path

import pytest

from app.backup import (
    LOCK_NAME,
    BackupProblem,
    backup_if_due,
    backup_problems,
    prune_snapshots,
    snapshot_path,
)
from app.sqlite_storage import SqliteStorage

TODAY = date(2026, 12, 7)


@pytest.fixture()
def db_file(tmp_path: Path) -> Path:
    path = tmp_path / "codex.db"
    storage = SqliteStorage(path)
    storage.upsert_code({"code": "ABC123", "created_at": "2026-12-01T00:00:00+00:00"})
    storage.close()
    return path


@pytest.fixture()
def backup_dir(tmp_path: Path) -> Path:
    return tmp_path / "backups"


def _snapshot_names(directory: Path) -> list[str]:
    return sorted(p.name for p in directory.glob("codex-*.db"))


def _codes_in(snapshot: Path) -> list[str]:
    with sqlite3.connect(snapshot) as conn:
        return [row[0] for row in conn.execute("SELECT code FROM codes")]


def test_snapshot_path_is_named_after_the_day(backup_dir: Path) -> None:
    assert snapshot_path(backup_dir, TODAY) == backup_dir / "codex-2026-12-07.db"


def test_creates_a_restorable_snapshot(db_file: Path, backup_dir: Path) -> None:
    created = backup_if_due(db_file, backup_dir, TODAY)

    assert created == snapshot_path(backup_dir, TODAY)
    assert _codes_in(created) == ["ABC123"]


def test_snapshot_includes_uncheckpointed_wal_data(
    db_file: Path, backup_dir: Path
) -> None:
    writer = SqliteStorage(db_file)
    writer.upsert_code({"code": "WALONLY", "created_at": "2026-12-02T00:00:00+00:00"})
    try:
        created = backup_if_due(db_file, backup_dir, TODAY)
    finally:
        writer.close()

    assert created is not None
    assert sorted(_codes_in(created)) == ["ABC123", "WALONLY"]


def test_skips_when_todays_snapshot_exists(db_file: Path, backup_dir: Path) -> None:
    backup_if_due(db_file, backup_dir, TODAY)

    assert backup_if_due(db_file, backup_dir, TODAY) is None


def test_leaves_no_temporary_files_behind(db_file: Path, backup_dir: Path) -> None:
    backup_if_due(db_file, backup_dir, TODAY)
    backup_if_due(db_file, backup_dir, TODAY)

    assert sorted(p.name for p in backup_dir.iterdir()) == [
        LOCK_NAME,
        "codex-2026-12-07.db",
    ]


def test_does_not_create_a_missing_database(tmp_path: Path, backup_dir: Path) -> None:
    missing = tmp_path / "missing.db"

    with pytest.raises(sqlite3.OperationalError):
        backup_if_due(missing, backup_dir, TODAY)

    assert not missing.exists()
    assert _snapshot_names(backup_dir) == []


def test_skips_without_copying_when_another_process_holds_the_lock(
    db_file: Path, backup_dir: Path
) -> None:
    backup_dir.mkdir()
    with (backup_dir / LOCK_NAME).open("w") as other_worker:
        fcntl.flock(other_worker, fcntl.LOCK_EX)

        assert backup_if_due(db_file, backup_dir, TODAY) is None

    assert _snapshot_names(backup_dir) == []
    assert not list(backup_dir.glob(".tmp-*"))


def test_prunes_oldest_snapshots_beyond_keep(db_file: Path, backup_dir: Path) -> None:
    for day in range(1, 6):
        backup_if_due(db_file, backup_dir, date(2026, 12, day), keep=3)

    assert _snapshot_names(backup_dir) == [
        "codex-2026-12-03.db",
        "codex-2026-12-04.db",
        "codex-2026-12-05.db",
    ]


def test_prune_ignores_files_that_are_not_snapshots(backup_dir: Path) -> None:
    backup_dir.mkdir()
    (backup_dir / "notes.txt").write_text("keep me")
    (backup_dir / "codex-2026-12-01.db").write_text("")

    removed = prune_snapshots(backup_dir, keep=0)

    assert [p.name for p in removed] == ["codex-2026-12-01.db"]
    assert (backup_dir / "notes.txt").exists()


def _touch_snapshot(directory: Path, day: date) -> None:
    directory.mkdir(exist_ok=True)
    snapshot_path(directory, day).write_text("")


@pytest.mark.parametrize("newest_day", [date(2026, 12, 7), date(2026, 12, 6)])
def test_no_problem_when_newest_snapshot_is_today_or_yesterday(
    backup_dir: Path, newest_day: date
) -> None:
    _touch_snapshot(backup_dir, newest_day)

    assert backup_problems(backup_dir, TODAY) == ()


def test_reports_stale_backup_with_the_date_of_the_newest_one(backup_dir: Path) -> None:
    _touch_snapshot(backup_dir, date(2026, 12, 1))
    _touch_snapshot(backup_dir, date(2026, 12, 5))

    assert backup_problems(backup_dir, TODAY) == (
        BackupProblem("backup_stale", "No database backup since 2026-12-05"),
    )


@pytest.mark.parametrize("create_directory", [True, False])
def test_reports_missing_backup_when_there_are_no_snapshots(
    backup_dir: Path, create_directory: bool
) -> None:
    if create_directory:
        backup_dir.mkdir()

    assert backup_problems(backup_dir, TODAY) == (
        BackupProblem("backup_missing", "No database backups found"),
    )


def test_reports_backups_not_configured_when_there_is_no_directory() -> None:
    assert backup_problems(None, TODAY) == (
        BackupProblem("backup_not_configured", "Database backups are not configured"),
    )


def test_ignores_files_that_are_not_dated_snapshots(backup_dir: Path) -> None:
    backup_dir.mkdir()
    (backup_dir / "codex-notes.db").write_text("")

    assert backup_problems(backup_dir, TODAY) == (
        BackupProblem("backup_missing", "No database backups found"),
    )
