"""
Tests for POST /work-events, POST /work-events/batch, GET /work-events and DELETE /work-events.

A work event records one day: hours worked, or a whole day of vacation or sickness.
Events are identified by a client-generated UUID that makes saves idempotent.
"""

import pytest

from app.main import create_app


@pytest.fixture()
def client():
    """Create test client backed by in-memory SQLite."""
    app = create_app(":memory:")
    app.config["TESTING"] = True
    with app.test_client() as test_client:
        yield test_client


@pytest.fixture()
def auth_token(client):
    """Generate a valid token for testing."""
    code = client.post("/generate-code").get_json()["code"]
    token = client.post("/generate-token", json={"code": code}).get_json()["token"]
    return client, code, token


def _valid_event(**overrides):
    base = {
        "id": "work-abc-123",
        "date": "2026-12-01",
        "timestamp": "2026-12-01T17:00:00.000Z",
        "kind": "worked",
        "hours": 7.5,
    }
    return {**base, **overrides}


# --- POST /work-events ---


def test_save_work_event_returns_200(auth_token):
    """POST /work-events returns 200 for a valid event."""
    test_client, _, token = auth_token
    response = test_client.post(
        "/work-events",
        json={"event": _valid_event()},
        headers={"Authorization": f"Bearer {token}"},
    )
    assert response.status_code == 200
    assert response.get_json()["status"] == "saved"


def test_save_work_event_requires_token(client):
    """POST /work-events returns 401 without a token."""
    response = client.post("/work-events", json={"event": _valid_event()})
    assert response.status_code == 401


def test_duplicate_work_event_is_idempotent(auth_token):
    """Posting a work event with a duplicate id stores only one event."""
    test_client, _, token = auth_token
    headers = {"Authorization": f"Bearer {token}"}

    test_client.post("/work-events", json={"event": _valid_event()}, headers=headers)
    test_client.post("/work-events", json={"event": _valid_event()}, headers=headers)

    events = test_client.get("/work-events", headers=headers).get_json()["events"]
    assert len(events) == 1


def test_missing_event_object_returns_400(auth_token):
    """POST /work-events without an 'event' object returns 400."""
    test_client, _, token = auth_token
    response = test_client.post(
        "/work-events", json={"nope": 1}, headers={"Authorization": f"Bearer {token}"}
    )
    assert response.status_code == 400


def test_work_event_without_required_field_returns_400(auth_token):
    """POST /work-events without a required field returns 400."""
    test_client, _, token = auth_token
    incomplete = {
        "date": "2026-12-01",
        "timestamp": "2026-12-01T17:00:00.000Z",
        "kind": "worked",
        "hours": 7.5,
    }
    response = test_client.post(
        "/work-events",
        json={"event": incomplete},
        headers={"Authorization": f"Bearer {token}"},
    )
    assert response.status_code == 400


@pytest.mark.parametrize(
    ("overrides", "bad_field"),
    [
        ({"kind": "worked", "hours": 0}, "hours"),
        ({"kind": "worked", "hours": -1}, "hours"),
        ({"kind": "vacation", "hours": 7.5}, "hours"),
        ({"kind": "sick", "hours": 1}, "hours"),
        ({"kind": "worked", "hours": 25}, "hours"),
        ({"kind": "holiday", "hours": 0}, "kind"),
    ],
)
def test_invalid_work_event_is_rejected(auth_token, overrides, bad_field):
    """Hours must fit the kind: positive and at most 24 when worked, zero for vacation and sick."""
    test_client, _, token = auth_token
    response = test_client.post(
        "/work-events",
        json={"event": _valid_event(**overrides)},
        headers={"Authorization": f"Bearer {token}"},
    )
    assert response.status_code == 400
    assert bad_field in response.get_json()["error"]


@pytest.mark.parametrize("kind", ["vacation", "sick"])
def test_day_off_event_with_zero_hours_is_accepted(auth_token, kind):
    """Vacation and sick days are saved with zero hours."""
    test_client, _, token = auth_token
    response = test_client.post(
        "/work-events",
        json={"event": _valid_event(kind=kind, hours=0)},
        headers={"Authorization": f"Bearer {token}"},
    )
    assert response.status_code == 200


def test_worked_event_with_exactly_24_hours_is_accepted(auth_token):
    test_client, _, token = auth_token
    response = test_client.post(
        "/work-events",
        json={"event": _valid_event(hours=24)},
        headers={"Authorization": f"Bearer {token}"},
    )
    assert response.status_code == 200


# --- GET /work-events ---


def test_get_work_events_requires_token(client):
    """GET /work-events returns 401 without a token."""
    assert client.get("/work-events").status_code == 401


def test_work_event_round_trips(auth_token):
    """A saved work event is returned with all fields intact."""
    test_client, _, token = auth_token
    headers = {"Authorization": f"Bearer {token}"}

    test_client.post(
        "/work-events/batch",
        json={"events": [_valid_event(hours=6.25)]},
        headers=headers,
    )

    response = test_client.get("/work-events", headers=headers)
    assert response.status_code == 200
    events = response.get_json()["events"]
    assert len(events) == 1
    ev = events[0]
    assert ev["id"] == "work-abc-123"
    assert ev["date"] == "2026-12-01"
    assert ev["timestamp"] == "2026-12-01T17:00:00.000Z"
    assert ev["kind"] == "worked"
    assert ev["hours"] == 6.25
    assert "received_at" in ev


def test_work_events_are_user_isolated(auth_token):
    """Work events from other users are not returned."""
    test_client, _, token1 = auth_token
    headers1 = {"Authorization": f"Bearer {token1}"}

    code2 = test_client.post("/generate-code").get_json()["code"]
    token2 = test_client.post("/generate-token", json={"code": code2}).get_json()[
        "token"
    ]
    headers2 = {"Authorization": f"Bearer {token2}"}

    test_client.post(
        "/work-events/batch",
        json={"events": [_valid_event(id="user1-work")]},
        headers=headers1,
    )
    test_client.post(
        "/work-events/batch",
        json={"events": [_valid_event(id="user2-work")]},
        headers=headers2,
    )

    events = test_client.get("/work-events", headers=headers1).get_json()["events"]
    assert [e["id"] for e in events] == ["user1-work"]


# --- Batch endpoint ---


def test_work_batch_requires_token(client):
    """POST /work-events/batch returns 401 without a token."""
    response = client.post("/work-events/batch", json={"events": [_valid_event()]})
    assert response.status_code == 401


def test_work_batch_saves_multiple_events(auth_token):
    """POST /work-events/batch saves all events and GET returns them."""
    test_client, _, token = auth_token
    headers = {"Authorization": f"Bearer {token}"}
    events = [
        _valid_event(id="w-1", date="2026-12-01"),
        _valid_event(id="w-2", date="2026-12-02"),
        _valid_event(id="w-3", date="2026-12-03", kind="vacation", hours=0),
    ]

    response = test_client.post(
        "/work-events/batch", json={"events": events}, headers=headers
    )

    assert response.status_code == 200
    assert response.get_json() == {"saved": 3, "duplicates": 0}
    stored = test_client.get("/work-events", headers=headers).get_json()["events"]
    assert len(stored) == 3


def test_work_batch_skips_duplicates(auth_token):
    """POST /work-events/batch reports duplicates without storing them twice."""
    test_client, _, token = auth_token
    headers = {"Authorization": f"Bearer {token}"}
    events = [_valid_event(id="w-dup-1"), _valid_event(id="w-dup-2")]

    test_client.post("/work-events/batch", json={"events": events}, headers=headers)
    response = test_client.post(
        "/work-events/batch", json={"events": events}, headers=headers
    )

    assert response.get_json() == {"saved": 0, "duplicates": 2}
    stored = test_client.get("/work-events", headers=headers).get_json()["events"]
    assert len(stored) == 2


def test_work_batch_invalid_event_returns_400(auth_token):
    """POST /work-events/batch returns 400 if any event fails validation."""
    test_client, _, token = auth_token
    headers = {"Authorization": f"Bearer {token}"}
    events = [_valid_event(id="ok"), {"id": "bad", "date": "2026-12-01"}]

    response = test_client.post(
        "/work-events/batch", json={"events": events}, headers=headers
    )

    assert response.status_code == 400
    body = response.get_json()
    assert body["field"] == "timestamp"
    assert body["index"] == 1
    assert body["id"] == "bad"
    assert "Field required" in body["message"]


def test_work_batch_without_events_array_returns_400(auth_token):
    test_client, _, token = auth_token
    response = test_client.post(
        "/work-events/batch",
        json={"events": "nope"},
        headers={"Authorization": f"Bearer {token}"},
    )
    assert response.status_code == 400


def test_work_batch_with_non_object_event_returns_400(auth_token):
    test_client, _, token = auth_token
    response = test_client.post(
        "/work-events/batch",
        json={"events": ["nope"]},
        headers={"Authorization": f"Bearer {token}"},
    )
    assert response.status_code == 400
    assert response.get_json()["index"] == 0


# --- DELETE /work-events ---


def test_delete_work_events_requires_token(client):
    """DELETE /work-events returns 401 without a token."""
    assert (
        client.delete("/work-events", json={"ids": ["work-abc-123"]}).status_code == 401
    )


def test_delete_work_events_removes_specified_ids(auth_token):
    """Deleted work event IDs are no longer returned by GET /work-events."""
    test_client, _, token = auth_token
    headers = {"Authorization": f"Bearer {token}"}

    test_client.post(
        "/work-events/batch",
        json={
            "events": [_valid_event(id="w1"), _valid_event(id="w2", date="2026-12-02")]
        },
        headers=headers,
    )

    response = test_client.delete("/work-events", json={"ids": ["w1"]}, headers=headers)
    assert response.status_code == 200
    assert response.get_json() == {"deleted": 1}

    remaining = test_client.get("/work-events", headers=headers).get_json()["events"]
    assert [e["id"] for e in remaining] == ["w2"]


def test_delete_work_events_with_unknown_id_is_a_noop(auth_token):
    """Deleting a non-existent work event ID returns 200 and causes no error."""
    test_client, _, token = auth_token
    response = test_client.delete(
        "/work-events",
        json={"ids": ["does-not-exist"]},
        headers={"Authorization": f"Bearer {token}"},
    )
    assert response.status_code == 200


def test_delete_work_events_only_affects_requesting_user(auth_token):
    """A user cannot delete another user's work events."""
    test_client, _, token1 = auth_token
    headers1 = {"Authorization": f"Bearer {token1}"}

    code2 = test_client.post("/generate-code").get_json()["code"]
    token2 = test_client.post("/generate-token", json={"code": code2}).get_json()[
        "token"
    ]
    headers2 = {"Authorization": f"Bearer {token2}"}

    test_client.post(
        "/work-events", json={"event": _valid_event(id="shared-id")}, headers=headers2
    )

    test_client.delete("/work-events", json={"ids": ["shared-id"]}, headers=headers1)

    events = test_client.get("/work-events", headers=headers2).get_json()["events"]
    assert len(events) == 1


def test_delete_work_events_missing_ids_key_returns_400(auth_token):
    """DELETE /work-events without an 'ids' key returns 400."""
    test_client, _, token = auth_token
    response = test_client.delete(
        "/work-events",
        json={"not_ids": []},
        headers={"Authorization": f"Bearer {token}"},
    )
    assert response.status_code == 400
