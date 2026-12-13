"""
Repository layer for log and code storage.

Provides framework-independent data access on top of SQLite, hiding storage details.
"""

import secrets
import threading
from datetime import UTC, datetime
from typing import Any, cast

from .sqlite_storage import (
    AsthmaMedicineEventData,
    CodeEntry,
    EventKind,
    RitalinEventData,
    SqliteStorage,
    WorkEventData,
)


class CodeRepository:
    """
    Repository for managing authentication codes and tokens.

    Hides the storage implementation and provides a clean interface
    for code and token lifecycle operations.
    """

    def __init__(self, sqlite: SqliteStorage) -> None:
        self._sqlite = sqlite

    def create_code(self, code: str) -> None:
        """Store a new authentication code."""
        self._sqlite.upsert_code(
            CodeEntry(code=code, created_at=datetime.now(UTC).isoformat())
        )

    def record_login(self, code: str) -> bool:
        """
        Record a login attempt for a code.

        Returns:
            True if the code exists and login was recorded, False if not found.
        """
        return self._sqlite.record_login(code, datetime.now(UTC).isoformat())

    def generate_token(self, code: str) -> str | None:
        """
        Issue a new independent token for a code.

        Returns:
            The token string, or None if the code does not exist.
        """
        token = secrets.token_hex(32)
        try:
            self._sqlite.add_hashed_token(code, token, datetime.now(UTC).isoformat())
        except ValueError:
            return None
        return token

    def get_code_for_token(self, token: str) -> str | None:
        """
        Return the code associated with a token.

        Returns:
            The code string, or None if the token is not recognised or is claimed
            by two different accounts.
        """
        hashed_code = self._sqlite.get_code_for_hashed_token(token)
        legacy_code = self._sqlite.get_code_for_token(token)
        if hashed_code and legacy_code and hashed_code != legacy_code:
            return None
        return hashed_code or legacy_code

    def validate_token(self, token: str) -> bool:
        """Return True if the token is valid, False otherwise."""
        return self.get_code_for_token(token) is not None


class LogRepository:
    """
    Repository for usage events: asthma medicine, Ritalin doses and work hours.

    Saving skips events whose ID is already stored for the user, so uploads are idempotent.
    """

    def __init__(self, sqlite: SqliteStorage) -> None:
        self._lock = threading.Lock()
        self._sqlite = sqlite

    def save_events_batch(self, code: str, events: list[dict[str, Any]]) -> int:
        """
        Save multiple usage events in one operation, skipping any with IDs that already exist.

        Returns the number of new events saved.
        """
        with self._lock:
            existing_ids = {e["id"] for e in self._sqlite.get_events(code)}
            existing_ids |= set(self._sqlite.get_tombstoned_ids(code, "asthma"))
            received_at = datetime.now(UTC).isoformat()
            new_events = [
                event for event in events if event.get("id") not in existing_ids
            ]
            for event in new_events:
                self._sqlite.insert_event(
                    code, cast(AsthmaMedicineEventData, event), received_at
                )
            return len(new_events)

    def save_event(self, code: str, event_data: dict[str, Any]) -> None:
        """Save a usage event for a user, skipping if the same id already exists."""
        self.save_events_batch(code, [event_data])

    def get_events(self, code: str) -> list[dict[str, Any]]:
        """
        Retrieve all usage events for a user.

        Returns:
            List of events with id, date, timestamp, type, count, preventive, received_at
        """
        return [cast(dict[str, Any], e) for e in self._sqlite.get_events(code)]

    def save_ritalin_events_batch(self, code: str, events: list[dict[str, Any]]) -> int:
        """
        Save multiple Ritalin dose events in one operation, skipping any with IDs that already exist.

        Returns the number of new events saved.
        """
        with self._lock:
            existing_ids = {e["id"] for e in self._sqlite.get_ritalin_events(code)}
            existing_ids |= set(self._sqlite.get_tombstoned_ids(code, "ritalin"))
            received_at = datetime.now(UTC).isoformat()
            new_events = [
                event for event in events if event.get("id") not in existing_ids
            ]
            for event in new_events:
                self._sqlite.insert_ritalin_event(
                    code, cast(RitalinEventData, event), received_at
                )
            return len(new_events)

    def save_ritalin_event(self, code: str, event_data: dict[str, Any]) -> None:
        """Save a Ritalin dose event for a user, skipping if the same id already exists."""
        self.save_ritalin_events_batch(code, [event_data])

    def get_ritalin_events(self, code: str) -> list[dict[str, Any]]:
        """
        Retrieve all Ritalin dose events for a user.

        Returns:
            List of events with id, date, timestamp, count, received_at
        """
        return [cast(dict[str, Any], e) for e in self._sqlite.get_ritalin_events(code)]

    def save_work_events_batch(self, code: str, events: list[dict[str, Any]]) -> int:
        """
        Save multiple work-hours events in one operation, skipping any with IDs that already exist.

        Returns the number of new events saved.
        """
        with self._lock:
            existing_ids = {e["id"] for e in self._sqlite.get_work_events(code)}
            existing_ids |= set(self._sqlite.get_tombstoned_ids(code, "work"))
            received_at = datetime.now(UTC).isoformat()
            new_events = [
                event for event in events if event.get("id") not in existing_ids
            ]
            for event in new_events:
                self._sqlite.insert_work_event(
                    code, cast(WorkEventData, event), received_at
                )
            return len(new_events)

    def save_work_event(self, code: str, event_data: dict[str, Any]) -> None:
        """Save a work-hours event for a user, skipping if the same id already exists."""
        self.save_work_events_batch(code, [event_data])

    def get_work_events(self, code: str) -> list[dict[str, Any]]:
        """
        Retrieve all work-hours events for a user.

        Returns:
            List of events with id, date, timestamp, kind, hours, received_at
        """
        return [cast(dict[str, Any], e) for e in self._sqlite.get_work_events(code)]

    def get_deleted_ids(self, code: str, kind: EventKind) -> list[str]:
        """Return ids deleted within the last 90 days, so other devices can drop those events."""
        return self._sqlite.get_tombstoned_ids(code, kind)

    def delete_events(self, code: str, ids: list[str]) -> None:
        """Remove asthma events by ID for a user. Unknown IDs are silently ignored."""
        for event_id in ids:
            self._sqlite.delete_event(code, event_id)

    def delete_ritalin_events(self, code: str, ids: list[str]) -> None:
        """Remove ritalin events by ID for a user. Unknown IDs are silently ignored."""
        for event_id in ids:
            self._sqlite.delete_ritalin_event(code, event_id)

    def delete_work_events(self, code: str, ids: list[str]) -> None:
        """Remove work-hours events by ID for a user. Unknown IDs are silently ignored."""
        for event_id in ids:
            self._sqlite.delete_work_event(code, event_id)
