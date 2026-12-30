"""
Tests for delete tombstones: the server remembers deleted event ids for 90 days,
returns them next to the events, and refuses to re-insert them.
"""

from collections.abc import Generator
from datetime import UTC, datetime, timedelta

import pytest

from app.main import create_app
from app.sqlite_storage import SqliteStorage

KINDS = ["asthma", "ritalin", "work"]

ENDPOINTS = {"asthma": "/events", "ritalin": "/ritalin-events", "work": "/work-events"}

EVENTS = {
    "asthma": {
        "date": "2026-02-21",
        "timestamp": "2026-02-21T14:30:00.000Z",
        "type": "ventoline",
        "count": 2,
        "preventive": False,
    },
    "ritalin": {
        "date": "2026-02-21",
        "timestamp": "2026-02-21T08:00:00.000Z",
        "count": 1,
    },
    "work": {
        "date": "2026-02-21",
        "timestamp": "2026-02-21T17:00:00.000Z",
        "kind": "worked",
        "hours": 7.5,
    },
}


@pytest.fixture()
def storage() -> Generator[SqliteStorage]:
    s = SqliteStorage(":memory:")
    yield s
    s.close()


@pytest.fixture()
def client():
    app = create_app(":memory:")
    app.config["TESTING"] = True
    with app.test_client() as test_client:
        yield test_client


def _signed_in(client) -> dict[str, str]:
    code = client.post("/generate-code").get_json()["code"]
    token = client.post("/generate-token", json={"code": code}).get_json()["token"]
    return {"Authorization": f"Bearer {token}"}


def _event(kind: str, event_id: str) -> dict:
    return {"id": event_id, **EVENTS[kind]}


def _delete(
    storage: SqliteStorage,
    kind: str,
    code: str,
    event_id: str,
    now: datetime | None = None,
) -> None:
    {
        "asthma": storage.delete_event,
        "ritalin": storage.delete_ritalin_event,
        "work": storage.delete_work_event,
    }[kind](code, event_id, now=now)


# --- storage ---


@pytest.mark.parametrize("kind", KINDS)
def test_deleting_an_id_records_a_tombstone_even_if_the_event_was_never_stored(
    storage, kind
):
    _delete(storage, kind, "ABC123", "never-uploaded")

    assert storage.get_tombstoned_ids("ABC123", kind) == ["never-uploaded"]


def test_tombstones_are_separate_per_kind_and_per_code(storage):
    storage.delete_event("ABC123", "a")

    assert storage.get_tombstoned_ids("ABC123", "ritalin") == []
    assert storage.get_tombstoned_ids("OTHER1", "asthma") == []


def test_tombstones_older_than_ninety_days_are_ignored(storage):
    now = datetime(2026, 12, 13, tzinfo=UTC)
    storage.delete_event("ABC123", "old", now=now - timedelta(days=91))
    storage.delete_event("ABC123", "recent", now=now - timedelta(days=89))

    assert storage.get_tombstoned_ids("ABC123", "asthma", now=now) == ["recent"]


def test_deleting_purges_expired_tombstones(storage):
    now = datetime(2026, 12, 13, tzinfo=UTC)
    storage.delete_event("ABC123", "old", now=now - timedelta(days=91))
    storage.delete_event("ABC123", "new", now=now)

    stored = storage._conn.execute("SELECT id FROM event_tombstones").fetchall()
    assert [row["id"] for row in stored] == ["new"]


# --- endpoints ---


@pytest.mark.parametrize("kind", KINDS)
def test_get_returns_an_empty_deleted_list_for_a_new_user(client, kind):
    headers = _signed_in(client)

    assert client.get(ENDPOINTS[kind], headers=headers).get_json()["deleted"] == []


@pytest.mark.parametrize("kind", KINDS)
def test_get_lists_deleted_ids_including_ones_never_uploaded(client, kind):
    headers = _signed_in(client)
    client.post(
        f"{ENDPOINTS[kind]}/batch",
        json={"events": [_event(kind, "stored")]},
        headers=headers,
    )

    client.delete(
        ENDPOINTS[kind], json={"ids": ["stored", "never-uploaded"]}, headers=headers
    )

    body = client.get(ENDPOINTS[kind], headers=headers).get_json()
    assert body["events"] == []
    assert sorted(body["deleted"]) == ["never-uploaded", "stored"]


@pytest.mark.parametrize("kind", KINDS)
def test_uploading_a_deleted_id_is_ignored_and_counted_as_a_duplicate(client, kind):
    headers = _signed_in(client)
    client.delete(ENDPOINTS[kind], json={"ids": ["gone"]}, headers=headers)

    response = client.post(
        f"{ENDPOINTS[kind]}/batch",
        json={"events": [_event(kind, "gone"), _event(kind, "fresh")]},
        headers=headers,
    )

    assert response.get_json() == {"saved": 1, "duplicates": 1}
    events = client.get(ENDPOINTS[kind], headers=headers).get_json()["events"]
    assert [e["id"] for e in events] == ["fresh"]


@pytest.mark.parametrize("kind", KINDS)
def test_single_event_upload_of_a_deleted_id_is_ignored(client, kind):
    headers = _signed_in(client)
    client.delete(ENDPOINTS[kind], json={"ids": ["gone"]}, headers=headers)

    client.post(ENDPOINTS[kind], json={"event": _event(kind, "gone")}, headers=headers)
    client.post(ENDPOINTS[kind], json={"event": _event(kind, "fresh")}, headers=headers)

    events = client.get(ENDPOINTS[kind], headers=headers).get_json()["events"]
    assert [e["id"] for e in events] == ["fresh"]


@pytest.mark.parametrize("kind", KINDS)
def test_deleted_ids_are_not_shared_between_users(client, kind):
    first = _signed_in(client)
    second = _signed_in(client)
    client.delete(ENDPOINTS[kind], json={"ids": ["mine"]}, headers=first)

    assert client.get(ENDPOINTS[kind], headers=second).get_json()["deleted"] == []
