"""Tests for the screenshot tool: its seed data must stay valid, and it must actually produce images."""

import subprocess
import sys
from datetime import date
from pathlib import Path

import pytest

from app.main import AsthmaMedicineEvent, RitalinEvent, WorkEvent
from tools import screenshot_states as tool

BACKEND_DIR = Path(__file__).resolve().parents[1]
WEDNESDAY = date(2026, 3, 18)
PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"


@pytest.mark.parametrize(
    ("base", "expected"),
    [
        (date(2026, 3, 18), date(2026, 3, 14)),  # Wednesday
        (date(2026, 3, 14), date(2026, 3, 14)),  # already a Saturday
        (date(2026, 3, 15), date(2026, 3, 14)),  # Sunday
        (date(2026, 3, 20), date(2026, 3, 14)),  # Friday
    ],
)
def test_last_saturday_is_the_latest_saturday_on_or_before_the_date(
    base: date, expected: date
) -> None:
    assert tool.last_saturday(base) == expected
    assert expected.weekday() == 5


def test_christmas_day_is_in_the_same_year() -> None:
    assert tool.christmas_day(date(2027, 3, 1)) == date(2027, 12, 25)


@pytest.mark.parametrize(
    ("make_events", "model"),
    [
        (tool.asthma_history, AsthmaMedicineEvent),
        (tool.ritalin_history, RitalinEvent),
        (tool.work_history, WorkEvent),
    ],
)
def test_seed_events_are_accepted_by_the_backend_models(make_events, model) -> None:
    events = make_events(WEDNESDAY)

    assert events
    for event in events:
        model(**event)
    assert len({event["id"] for event in events}) == len(events)


def test_work_history_covers_the_workdays_of_the_month_up_to_today_with_two_days_off() -> (
    None
):
    events = tool.work_history(WEDNESDAY)
    days = [date.fromisoformat(str(event["date"])) for event in events]

    assert days == [
        d for d in days if d.weekday() < 5 and date(2026, 3, 1) <= d <= WEDNESDAY
    ]
    assert WEDNESDAY in days
    assert sorted(str(e["kind"]) for e in events if e["kind"] != "worked") == [
        "sick",
        "vacation",
    ]
    assert {e["hours"] for e in events if e["kind"] == "worked"} == {7.5}


def test_scenario_names_are_unique() -> None:
    names = [scenario.name for scenario in tool.SCENARIOS]

    assert len(set(names)) == len(names)


@pytest.mark.parametrize(
    ("only", "expected"),
    [
        ([], len(tool.SCENARIOS)),
        (["work"], sum("work" in s.name for s in tool.SCENARIOS)),
        (["sync-signed-in", "ritalin-empty"], 2),
        (["no-such-state"], 0),
    ],
)
def test_only_filters_scenarios_by_name_fragment(
    only: list[str], expected: int
) -> None:
    assert len(tool.select_scenarios(tool.SCENARIOS, only)) == expected


def test_init_script_pins_the_date_seeds_storage_and_points_at_the_backend() -> None:
    script = tool.init_script(
        WEDNESDAY, {"work-entries": "[]"}, "http://127.0.0.1:1234"
    )

    assert 'Temporal.PlainDate.from("2026-03-18")' in script
    assert 'localStorage.setItem("work-entries", "[]")' in script
    assert 'window.backendUrl = "http://127.0.0.1:1234"' in script


def test_script_writes_images_for_a_signed_out_and_a_signed_in_state(
    tmp_path: Path,
) -> None:
    result = subprocess.run(
        [
            sys.executable,
            "-m",
            "tools.screenshot_states",
            "--only",
            "work-today-weekend",
            "sync-signed-in",
            "--viewport",
            "mobile",
            "--today",
            "2026-03-18",
            "--out",
            str(tmp_path),
        ],
        cwd=BACKEND_DIR,
        capture_output=True,
        text=True,
        timeout=120,
        check=False,
    )

    assert result.returncode == 0, result.stdout + result.stderr
    images = sorted(path.name for path in tmp_path.glob("*.png"))
    assert images == ["sync-signed-in-mobile.png", "work-today-weekend-mobile.png"]
    assert all(
        path.read_bytes().startswith(PNG_SIGNATURE) for path in tmp_path.glob("*.png")
    )


def test_script_reports_unknown_states_with_a_non_zero_exit(tmp_path: Path) -> None:
    result = subprocess.run(
        [
            sys.executable,
            "-m",
            "tools.screenshot_states",
            "--only",
            "no-such-state",
            "--out",
            str(tmp_path),
        ],
        cwd=BACKEND_DIR,
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )

    assert result.returncode == 2
    assert "--list" in result.stdout
