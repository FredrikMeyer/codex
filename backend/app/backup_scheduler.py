"""Runs the daily database snapshot on a background thread inside the app."""

import logging
import threading
from collections.abc import Callable
from datetime import UTC, date, datetime
from pathlib import Path

from .backup import backup_if_due

logger = logging.getLogger(__name__)

CHECK_INTERVAL_SECONDS = 3600.0


def _today_utc() -> date:
    return datetime.now(UTC).date()


class BackupScheduler:
    """Checks periodically whether today's snapshot exists and creates it if not.

    Checking on start-up as well as on a timer means a restart that straddled
    the usual backup time still gets caught up.
    """

    def __init__(
        self,
        db_path: Path,
        directory: Path,
        keep: int,
        interval_seconds: float = CHECK_INTERVAL_SECONDS,
        today: Callable[[], date] = _today_utc,
    ) -> None:
        self._db_path = db_path
        self._directory = directory
        self._keep = keep
        self._interval_seconds = interval_seconds
        self._today = today
        self._stopping = threading.Event()
        self._thread = threading.Thread(
            target=self._run, name="daily-backup", daemon=True
        )

    def start(self) -> None:
        self._thread.start()

    def stop(self) -> None:
        self._stopping.set()
        self._thread.join()

    def is_running(self) -> bool:
        return self._thread.is_alive()

    def _run(self) -> None:
        while not self._stopping.is_set():
            self._backup_once()
            self._stopping.wait(self._interval_seconds)

    def _backup_once(self) -> None:
        try:
            created = backup_if_due(
                self._db_path, self._directory, self._today(), self._keep
            )
        except Exception:
            logger.exception("Daily database backup failed")
            return
        if created:
            logger.info("Created database snapshot %s", created)
