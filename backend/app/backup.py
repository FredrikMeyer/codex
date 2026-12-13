"""Daily SQLite snapshots: copies the database to a dated file and prunes old copies."""

import fcntl
import os
import sqlite3
import tempfile
from dataclasses import dataclass
from datetime import date, timedelta
from pathlib import Path

SNAPSHOT_PREFIX = "codex-"
SNAPSHOT_SUFFIX = ".db"
DEFAULT_KEEP = 30
LOCK_NAME = ".backup.lock"


def snapshot_path(directory: Path, day: date) -> Path:
    return directory / f"{SNAPSHOT_PREFIX}{day.isoformat()}{SNAPSHOT_SUFFIX}"


def _copy_database(db_path: Path, destination: Path) -> None:
    """Copy via SQLite's backup API so committed WAL data is included."""
    source = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
    try:
        target = sqlite3.connect(destination)
        try:
            source.backup(target)
        finally:
            target.close()
    finally:
        source.close()


def prune_snapshots(directory: Path, keep: int) -> tuple[Path, ...]:
    """Delete all but the newest `keep` snapshots; return the deleted paths."""
    snapshots = sorted(directory.glob(f"{SNAPSHOT_PREFIX}*{SNAPSHOT_SUFFIX}"))
    expired = tuple(snapshots[: max(len(snapshots) - keep, 0)])
    for path in expired:
        path.unlink()
    return expired


def _write_snapshot(db_path: Path, destination: Path) -> None:
    """Copy to a temporary file and rename, so a partial snapshot is never visible."""
    fd, tmp_name = tempfile.mkstemp(
        dir=destination.parent, prefix=".tmp-", suffix=SNAPSHOT_SUFFIX
    )
    os.close(fd)
    tmp = Path(tmp_name)
    try:
        _copy_database(db_path, tmp)
        os.replace(tmp, destination)
    finally:
        tmp.unlink(missing_ok=True)


def backup_if_due(
    db_path: Path, directory: Path, today: date, keep: int = DEFAULT_KEEP
) -> Path | None:
    """Create today's snapshot unless it exists; return its path if created.

    Safe to call from several processes: an exclusive, non-blocking lock means
    only one caller copies the database, and the others return immediately.
    The OS releases the lock if the holder dies, so it can never go stale.
    """
    directory.mkdir(parents=True, exist_ok=True)
    with (directory / LOCK_NAME).open("w") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return None

        destination = snapshot_path(directory, today)
        if destination.exists():
            return None

        _write_snapshot(db_path, destination)
        prune_snapshots(directory, keep)
        return destination


@dataclass(frozen=True)
class BackupProblem:
    code: str
    message: str


def _snapshot_day(path: Path) -> date | None:
    stem = path.name.removeprefix(SNAPSHOT_PREFIX).removesuffix(SNAPSHOT_SUFFIX)
    try:
        return date.fromisoformat(stem)
    except ValueError:
        return None


def backup_problems(directory: Path | None, today: date) -> tuple[BackupProblem, ...]:
    """Describe what is wrong with the backups, or return nothing if they are healthy.

    The newest snapshot may be from yesterday, because today's is created within
    the hour after midnight UTC.
    """
    if directory is None:
        return (
            BackupProblem(
                "backup_not_configured", "Database backups are not configured"
            ),
        )

    days = [
        day
        for path in directory.glob(f"{SNAPSHOT_PREFIX}*{SNAPSHOT_SUFFIX}")
        if (day := _snapshot_day(path))
    ]
    if not days:
        return (BackupProblem("backup_missing", "No database backups found"),)

    newest = max(days)
    if newest < today - timedelta(days=1):
        return (
            BackupProblem(
                "backup_stale", f"No database backup since {newest.isoformat()}"
            ),
        )
    return ()
