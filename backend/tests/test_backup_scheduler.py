"""Tests for the background thread that takes daily snapshots."""

import logging
import time
from collections.abc import Callable
from datetime import date
from pathlib import Path

import pytest

from app.backup import snapshot_path
from app.backup_scheduler import BackupScheduler
from app.main import create_app
from app.sqlite_storage import SqliteStorage

TODAY = date(2026, 12, 7)


@pytest.fixture()
def db_file(tmp_path: Path) -> Path:
    path = tmp_path / "codex.db"
    SqliteStorage(path).close()
    return path


def _wait_until(condition: Callable[[], bool], timeout: float = 5.0) -> bool:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if condition():
            return True
        time.sleep(0.01)
    return condition()


def _scheduler(db_file: Path, backup_dir: Path) -> BackupScheduler:
    return BackupScheduler(
        db_file, backup_dir, keep=30, interval_seconds=0.01, today=lambda: TODAY
    )


def test_takes_a_snapshot_as_soon_as_it_starts(db_file: Path, tmp_path: Path) -> None:
    backup_dir = tmp_path / "backups"
    scheduler = _scheduler(db_file, backup_dir)

    scheduler.start()
    try:
        assert _wait_until(snapshot_path(backup_dir, TODAY).exists)
    finally:
        scheduler.stop()


def test_takes_a_new_snapshot_when_the_day_changes(db_file: Path, tmp_path: Path) -> None:
    backup_dir = tmp_path / "backups"
    days = [date(2026, 12, 7)]
    scheduler = BackupScheduler(
        db_file, backup_dir, keep=30, interval_seconds=0.01, today=lambda: days[0]
    )

    scheduler.start()
    try:
        assert _wait_until(snapshot_path(backup_dir, days[0]).exists)
        days[0] = date(2026, 12, 8)
        assert _wait_until(snapshot_path(backup_dir, days[0]).exists)
    finally:
        scheduler.stop()


def test_keeps_running_and_logs_when_a_backup_fails(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    missing_db = tmp_path / "missing.db"
    backup_dir = tmp_path / "backups"
    scheduler = _scheduler(missing_db, backup_dir)

    with caplog.at_level(logging.ERROR):
        scheduler.start()
        try:
            assert _wait_until(lambda: len(caplog.records) >= 2)
        finally:
            scheduler.stop()

    assert "Daily database backup failed" in caplog.text


def test_stop_ends_the_thread(db_file: Path, tmp_path: Path) -> None:
    scheduler = _scheduler(db_file, tmp_path / "backups")
    scheduler.start()

    scheduler.stop()

    assert not scheduler.is_running()


def test_create_app_starts_backups_when_backup_dir_is_configured(
    db_file: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    backup_dir = tmp_path / "backups"
    monkeypatch.setenv("BACKUP_DIR", str(backup_dir))

    app = create_app(data_file=tmp_path / "storage.json", db_file=db_file)
    try:
        assert _wait_until(lambda: any(backup_dir.glob("codex-*.db")))
    finally:
        app.extensions["backup_scheduler"].stop()


def test_create_app_does_not_back_up_without_backup_dir(
    db_file: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("BACKUP_DIR", raising=False)

    app = create_app(data_file=tmp_path / "storage.json", db_file=db_file)

    assert "backup_scheduler" not in app.extensions
