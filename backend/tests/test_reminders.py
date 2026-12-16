from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, date, datetime, timedelta
from unittest.mock import Mock
from uuid import uuid4

import pytest

from app.push import run_checks
from app.reminders import Preferences, checks, next_check, work_check, work_message
from app.sqlite_storage import SqliteStorage
from tests.test_push import DEVICE, HEADERS, subscription
from tests.test_push import push as push_fixture

push = push_fixture
FRIDAY = datetime(2026, 5, 15, 14, 30, tzinfo=UTC)


def register(client, **settings):
    response = client.post(
        DEVICE, headers=HEADERS, json={**subscription(), "preferences": settings}
    )
    assert response.status_code == 200
    return response.json


def log(store, day, kind="worked", event_id="a"):
    store.insert_work_event(
        "OWNER1",
        {
            "id": event_id + day,
            "date": day,
            "timestamp": "2026-05-01T12:00:00Z",
            "kind": kind,
            "hours": 3 if kind == "worked" else 0,
        },
        "now",
    )


def test_settings(push):
    client, store = push
    assert register(client)["nextCheck"] is None
    assert register(client, work="daily")["nextCheck"]
    assert client.get(DEVICE, headers=HEADERS).json["preferences"]["at"] == "16:30"
    for bad in [
        {"work": "weekend"},
        {"zone": "Mars/Base"},
        {"resume": "2026-02-29"},
        {"at": "24:00"},
        {"report": "false"},
    ]:
        assert (
            client.post(
                DEVICE, headers=HEADERS, json={**subscription(), "preferences": bad}
            ).status_code
            == 400
        )
    assert len(store.active_push_devices()) == 1


def test_dst_pause_and_holidays():
    settings = Preferences(work="daily")
    assert next_check(settings, FRIDAY) == "2026-05-18T14:30:00+00:00"
    assert (
        next_check(Preferences(work="friday", resume="2026-12-24"), FRIDAY)
        == "2027-01-08T15:30:00+00:00"
    )
    assert not work_check(settings, date(2026, 4, 6))
    assert not work_check(settings, date(2026, 5, 14))
    assert not work_check(settings, date(2026, 5, 16))
    for day, hour in [(date(2026, 3, 29), 1), (date(2026, 10, 25), 0)]:
        [(kind, at)] = checks(Preferences(ritalin="02:30"), day)
        assert kind == "ritalin" and at.hour == hour and at.minute == 30


@pytest.mark.parametrize("kind", ["worked", "sick", "vacation"])
def test_skip_recorded_days_and_expired_window(push, kind):
    client, store = push
    sender = Mock()
    sender.send.return_value = 200
    register(client, work="daily")
    log(store, "2026-05-15", kind)
    assert run_checks(store, sender, FRIDAY) == (0, 0)
    store.delete_work_event("OWNER1", "a2026-05-15")
    for delta in (-1, 15):
        assert run_checks(store, sender, FRIDAY + timedelta(minutes=delta)) == (0, 0)
    assert run_checks(store, sender, FRIDAY + timedelta(minutes=5)) == (1, 0)
    assert sender.send.call_args.kwargs["ttl"] == 600
    assert sender.send.call_args.args[2] == {
        "kind": "day",
        "date": "2026-05-15",
        "missing": ["2026-05-15"],
    }


def test_friday_and_month_review(push):
    _, store = push
    for day in ["11", "13", "15"]:
        log(store, "2026-05-" + day)
    assert work_message(store, "OWNER1", FRIDAY.date(), "week") == {
        "kind": "week",
        "date": "2026-05-15",
        "missing": ["2026-05-12"],
    }
    log(store, "2026-05-15", "vacation", "b")
    assert work_message(store, "OWNER1", FRIDAY.date(), "week") is None
    month_day = date(2026, 5, 29)
    assert work_check(Preferences(work="friday", monthEnd=True), month_day) == "month"
    result = work_message(store, "OWNER1", month_day, "month")
    assert result and result["missing"][0] == "2026-05-04"
    across = work_message(store, "OWNER1", date(2026, 7, 3), "week")
    assert across and across["missing"][0] == "2026-06-29"


def test_atomic_claim_across_process_connections(push, tmp_path):
    client, store = push
    register(client, work="daily")
    sender = Mock()
    sender.send.return_value = 200
    second = SqliteStorage(tmp_path / "push.db")
    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(
            pool.map(lambda db: run_checks(db, sender, FRIDAY), [store, second])
        )
    second.close()
    assert sorted(results) == [(0, 0), (1, 0)]
    register(client, work="friday")
    assert run_checks(store, sender, FRIDAY) == (0, 0)
    sender.send.assert_called_once()
    row = store.active_push_devices()[0]
    client.delete(DEVICE, headers=HEADERS)
    assert not store.claim_reminder(row, "report", "2026-05-15")


def test_per_device_and_health_log_suppression(push):
    client, store = push
    register(client, work="daily", preventive="16:30", ritalin="16:30")
    second = {
        **subscription("https://web.push.apple.com/device2"),
        "preferences": {"work": "daily"},
    }
    assert (
        client.post(
            f"/push/devices/{uuid4()}", headers=HEADERS, json=second
        ).status_code
        == 200
    )
    event = {
        "id": "e",
        "date": "2026-05-15",
        "timestamp": "2026-05-15T11:00:00Z",
        "count": 1,
    }
    assert (
        client.post(
            "/ritalin-events", headers=HEADERS, json={"event": event}
        ).status_code
        == 200
    )
    client.post(
        "/events",
        headers=HEADERS,
        json={"event": {**event, "type": "spray", "preventive": True}},
    )
    sender = Mock()
    sender.send.return_value = 200
    assert run_checks(store, sender, FRIDAY) == (2, 0)
    assert all(call.args[2]["kind"] == "day" for call in sender.send.call_args_list)


def test_backup_alert_resets_after_recovery(push, tmp_path):
    client, store = push
    register(client, backup=True)
    now = FRIDAY.replace(hour=8, minute=0)
    sender = Mock()
    sender.send.return_value = 200
    assert run_checks(store, sender, now, tmp_path) == (1, 0)
    assert run_checks(store, sender, now + timedelta(days=1), tmp_path) == (0, 0)
    (tmp_path / "codex-2026-05-17.db").touch()
    assert run_checks(store, sender, now + timedelta(days=2), tmp_path) == (0, 0)
    assert run_checks(store, sender, now + timedelta(days=4), tmp_path) == (1, 0)


def test_command_has_no_implicit_schedules(push):
    client, _ = push
    register(client)
    result = client.application.test_cli_runner().invoke(args=["send-reminders"])
    assert result.exit_code == 0
    assert "accepted: 0, failed: 0" in result.output
