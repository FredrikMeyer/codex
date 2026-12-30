"""Capture screenshots of the app in many states, for visual checks and bug reports.

Serves the real frontend (and, for signed-in states, a real backend on a temporary database)
on free ports, seeds browser storage, pins the date, and writes one PNG per state and viewport.

    ./screenshots.sh --list
    ./screenshots.sh --only work sync --viewport mobile
    ./screenshots.sh --today 2026-03-18 --out /tmp/shots
"""

import argparse
import functools
import http.server
import json
import logging
import os
import secrets
import tempfile
import threading
from collections.abc import Callable, Generator, Mapping, Sequence
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any

from playwright.sync_api import Browser, Page, sync_playwright
from playwright.sync_api import Error as PlaywrightError

BACKEND_DIR = Path(__file__).resolve().parents[1]
FRONTEND_DIR = BACKEND_DIR.parent / "frontend"
DEFAULT_OUT_DIR = BACKEND_DIR / "test_screenshots"  # git-ignored

VIEWPORTS: Mapping[str, tuple[int, int]] = {
    "desktop": (1200, 900),
    "mobile": (390, 844),
}

ASTHMA_KEY = "asthma-usage-entries"
RITALIN_KEY = "ritalin-usage-entries"
WORK_KEY = "work-entries"
TOKEN_KEY = "asthma-auth-token"
MIGRATED_KEY = "asthma-migrated-v2"

READY_TIMEOUT_MS = 5_000


# --- Seed data: pure functions of "today" -------------------------------------------------


def _event(prefix: str, day: date, hour: int, **fields: object) -> dict[str, object]:
    return {
        "id": f"demo-{prefix}-{day.isoformat()}",
        "date": day.isoformat(),
        "timestamp": f"{day.isoformat()}T{hour:02d}:00:00.000Z",
        **fields,
    }


def asthma_history(today: date) -> list[dict[str, object]]:
    """Two weeks of preventive spray every day and rescue doses on most days."""
    events: list[dict[str, object]] = []
    for age in range(14):
        day = today - timedelta(days=age)
        events.append(_event("spray", day, 8, type="spray", count=2, preventive=True))
        if age % 3 != 1:
            events.append(
                _event(
                    "ventoline",
                    day,
                    14,
                    type="ventoline",
                    count=1 + age % 3,
                    preventive=False,
                )
            )
    return events


def ritalin_history(today: date) -> list[dict[str, object]]:
    """Ten days of one or two doses."""
    return [
        _event("ritalin", today - timedelta(days=age), 8, count=1 + age % 2)
        for age in range(10)
    ]


def sparse_medication_history(today: date) -> Mapping[str, object]:
    """Matching gaps in both charts, including the first and last days of the window."""
    days = [today - timedelta(days=age) for age in (1, 2, 5, 7, 8, 12, 16, 17, 18, 23, 26)]
    return {
        ASTHMA_KEY: [
            _event("spray", day, 8, type="spray", count=2, preventive=True)
            for day in days
        ] + [
            _event("ventoline", day, 14, type="ventoline", count=1, preventive=False)
            for day in days[::2]
        ],
        RITALIN_KEY: [
            _event("ritalin", day, 8, count=1 + index % 2)
            for index, day in enumerate(days)
        ],
    }


def work_history(today: date) -> list[dict[str, object]]:
    """Every workday of the month up to and including today: 7.5 h, with a vacation and a sick day."""
    first = today.replace(day=1)
    workdays = [
        first + timedelta(days=offset)
        for offset in range((today - first).days + 1)
        if (first + timedelta(days=offset)).weekday() < 5
    ]
    days_off = {2: "vacation", 4: "sick"}
    return [
        _event(
            "work",
            day,
            17,
            kind=days_off.get(index, "worked"),
            hours=0 if index in days_off else 7.5,
        )
        for index, day in enumerate(workdays)
    ]


def last_saturday(base: date) -> date:
    """The latest Saturday on or before `base`."""
    return base - timedelta(days=(base.weekday() - 5) % 7)


def christmas_day(base: date) -> date:
    return date(base.year, 12, 25)


# --- Scenarios ----------------------------------------------------------------------------


def _same_day(base: date) -> date:
    return base


def _no_seed(today: date) -> Mapping[str, object]:
    return {}


def _do_nothing(page: Page, day: date) -> None:
    return None


def _open_sync_card(page: Page, day: date) -> None:
    page.locator("#sync-card > summary").click()


def _open_older_history(page: Page, day: date) -> None:
    page.get_by_role("button", name="Older").click()


def _open_todays_work_dialog(page: Page, day: date) -> None:
    page.locator(f".work-day[data-date='{day.isoformat()}']").click()


def _open_server_warning(page: Page, day: date) -> None:
    page.locator("#backend-warning-summary").click()


@dataclass(frozen=True)
class Scenario:
    """One named state of the app.

    `ready` is a selector that must be visible once `act` has run; `{date}` in it stands for the
    state's pinned date, which proves that the app really saw that date.
    """

    name: str
    description: str
    ready: str
    tab: str = "asthma"
    today: Callable[[date], date] = _same_day
    seed: Callable[[date], Mapping[str, object]] = _no_seed
    signed_in: bool = False
    status_problems: tuple[str, ...] = ()
    act: Callable[[Page, date], None] = _do_nothing
    full_page: bool = (
        True  # modals are fixed to the viewport, so they need a viewport capture
    )


SCENARIOS: tuple[Scenario, ...] = (
    Scenario("asthma-empty", "Asthma tab with no entries", ready="#count"),
    Scenario(
        "asthma-history",
        "Asthma tab with two weeks of preventive and rescue doses",
        ready=".entry",
        seed=lambda today: {ASTHMA_KEY: asthma_history(today)},
    ),
    Scenario(
        "asthma-history-older",
        "Older days on the last page of asthma history",
        ready="#entries-pagination .older:disabled",
        seed=lambda today: {ASTHMA_KEY: asthma_history(today)},
        act=_open_older_history,
    ),
    Scenario(
        "ritalin-empty",
        "Ritalin tab with no entries",
        tab="ritalin",
        ready="#ritalin-count",
    ),
    Scenario(
        "ritalin-history",
        "Ritalin tab with ten days of doses",
        tab="ritalin",
        ready=".entry",
        seed=lambda today: {RITALIN_KEY: ritalin_history(today)},
    ),
    Scenario(
        "asthma-chart-gaps",
        "Asthma trend with unlogged days",
        ready="#chart svg",
        seed=sparse_medication_history,
    ),
    Scenario(
        "ritalin-chart-gaps",
        "Ritalin trend with unlogged days",
        tab="ritalin",
        ready="#ritalin-chart svg",
        seed=sparse_medication_history,
    ),
    Scenario(
        "work-empty",
        "Work tab, nothing logged",
        tab="work",
        ready=".work-day[data-date='{date}']",
    ),
    Scenario(
        "work-logged",
        "Work tab, month logged with a vacation and a sick day",
        tab="work",
        ready=".work-day[data-date='{date}']",
        seed=lambda today: {WORK_KEY: work_history(today)},
    ),
    Scenario(
        "work-today-weekend",
        "Work tab when today is a Saturday",
        tab="work",
        ready=".work-day.weekend[data-date='{date}']",
        today=last_saturday,
    ),
    Scenario(
        "work-today-holiday",
        "Work tab when today is a public holiday (Christmas Day)",
        tab="work",
        ready=".work-day.holiday[data-date='{date}']",
        today=christmas_day,
    ),
    Scenario(
        "work-dialog",
        "Work tab with the day dialog open on today",
        tab="work",
        ready="#work-dialog[open]",
        full_page=False,
        act=_open_todays_work_dialog,
    ),
    Scenario(
        "sync-signed-out",
        "Cloud sync card expanded, not signed in",
        ready="#sync-card[open]",
        act=_open_sync_card,
    ),
    Scenario(
        "sync-signed-in",
        "Cloud sync card expanded, signed in to a real backend",
        ready="#sync-configured",
        signed_in=True,
        seed=lambda today: {ASTHMA_KEY: asthma_history(today)},
        act=_open_sync_card,
    ),
    Scenario(
        "sync-server-warning",
        "Signed in with the header warning open (server reports a missing backup)",
        ready="#backend-warning[open]",
        signed_in=True,
        status_problems=("No backup in the last 36 hours",),
        act=_open_server_warning,
    ),
)


def select_scenarios(
    scenarios: Sequence[Scenario], only: Sequence[str]
) -> list[Scenario]:
    """Scenarios whose name contains any of the `only` fragments; all of them when empty."""
    return [
        s for s in scenarios if not only or any(fragment in s.name for fragment in only)
    ]


# --- Servers ------------------------------------------------------------------------------


class _QuietHandler(http.server.SimpleHTTPRequestHandler):
    def log_message(self, format: str, *args: Any) -> None:
        return None


class _ParallelHTTPServer(http.server.ThreadingHTTPServer):
    """The browser fetches the ES modules in parallel; a small backlog resets some of them."""

    request_queue_size = 128


@contextmanager
def serving_frontend() -> Generator[str]:
    handler = functools.partial(_QuietHandler, directory=str(FRONTEND_DIR))
    server = _ParallelHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        yield f"http://127.0.0.1:{server.server_port}"
    finally:
        server.shutdown()
        server.server_close()


@dataclass(frozen=True)
class SignedInAccount:
    backend_url: str
    token: str


@contextmanager
def running_backend() -> Generator[SignedInAccount]:
    """A real backend on a temporary database, with one account that has a valid token."""
    from werkzeug.serving import make_server

    with tempfile.TemporaryDirectory() as directory:
        db_file = Path(directory) / "demo.db"
        # Importing `app` builds a module-level app, so point it at the temporary database first.
        os.environ["DB_FILE"] = str(db_file)
        os.environ["ALLOWED_ORIGINS"] = "*"
        os.environ.pop("PRODUCTION", None)
        from app.main import create_app
        from app.sqlite_storage import SqliteStorage

        token = secrets.token_hex(32)
        now = datetime.now(UTC).isoformat()
        storage = SqliteStorage(db_file)
        try:
            storage.upsert_code({"code": "DEMO01", "created_at": now})
            storage.add_hashed_token("DEMO01", token, now)
        finally:
            storage.close()

        logging.getLogger("werkzeug").setLevel(logging.ERROR)
        server = make_server("127.0.0.1", 0, create_app(db_file), threaded=True)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        try:
            yield SignedInAccount(f"http://127.0.0.1:{server.port}", token)
        finally:
            server.shutdown()


# --- Capture ------------------------------------------------------------------------------


def _encode(value: object) -> str:
    return value if isinstance(value, str) else json.dumps(value)


def init_script(
    today: date, storage: Mapping[str, str], backend_url: str | None
) -> str:
    """Runs before the app: pins Temporal's date, seeds localStorage, points the app at a backend.

    Chromium has Temporal, which ignores Playwright's clock, so it is pinned separately.
    """
    lines = [
        (
            "if (typeof Temporal !== 'undefined') "
            f"Temporal.Now.plainDateISO = () => Temporal.PlainDate.from({json.dumps(today.isoformat())});"
        ),
        *(
            f"localStorage.setItem({json.dumps(key)}, {json.dumps(value)});"
            for key, value in storage.items()
        ),
    ]
    if backend_url:
        lines.append(f"window.backendUrl = {json.dumps(backend_url)};")
    return "\n".join(lines)


def _mock_server_status(page: Page, backend_url: str, problems: Sequence[str]) -> None:
    body = json.dumps(
        {
            "ok": False,
            "problems": [
                {"code": "backup_missing", "message": message} for message in problems
            ],
        }
    )
    page.route(
        f"{backend_url}/status",
        lambda route: route.fulfill(
            status=200,
            content_type="application/json",
            headers={"Access-Control-Allow-Origin": "*"},
            body=body,
        ),
    )


def capture(
    browser: Browser,
    scenario: Scenario,
    viewport: str,
    frontend_url: str,
    base_day: date,
    account: SignedInAccount | None,
    out_dir: Path,
    full_page: bool,
) -> Path:
    width, height = VIEWPORTS[viewport]
    day = scenario.today(base_day)
    context = browser.new_context(
        viewport={"width": width, "height": height},
        reduced_motion="reduce",
        service_workers="block",
    )
    try:
        page = context.new_page()
        page.clock.set_fixed_time(
            datetime(day.year, day.month, day.day, 12, tzinfo=UTC)
        )
        storage = {
            MIGRATED_KEY: "true",
            **{k: _encode(v) for k, v in scenario.seed(day).items()},
        }
        if scenario.signed_in and account:
            storage[TOKEN_KEY] = account.token
        backend_url = account.backend_url if scenario.signed_in and account else None
        context.add_init_script(init_script(day, storage, backend_url))
        if scenario.status_problems and backend_url:
            _mock_server_status(page, backend_url, scenario.status_problems)

        page.goto(f"{frontend_url}/index.html?tab={scenario.tab}")
        scenario.act(page, day)
        page.locator(scenario.ready.format(date=day.isoformat())).first.wait_for(
            state="visible", timeout=READY_TIMEOUT_MS
        )

        # The app switches tab on start-up and CSS transitions fade the change; capturing mid-fade
        # shows the previous tab as still selected.
        page.wait_for_function(
            "() => document.getAnimations().length === 0", timeout=READY_TIMEOUT_MS
        )

        path = out_dir / f"{scenario.name}-{viewport}.png"
        page.screenshot(path=path, full_page=full_page and scenario.full_page)
        return path
    finally:
        context.close()


# --- Command line -------------------------------------------------------------------------


def parse_args(argv: Sequence[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("--list", action="store_true", help="list the states and exit")
    parser.add_argument(
        "--only",
        nargs="+",
        default=[],
        metavar="NAME",
        help="only states whose name contains NAME",
    )
    parser.add_argument(
        "--viewport", choices=["desktop", "mobile", "both"], default="both"
    )
    parser.add_argument(
        "--today",
        type=date.fromisoformat,
        default=None,
        metavar="YYYY-MM-DD",
        help="pin the app's date (default: the real date)",
    )
    parser.add_argument(
        "--out",
        type=Path,
        default=DEFAULT_OUT_DIR,
        help=f"output directory (default: {DEFAULT_OUT_DIR})",
    )
    parser.add_argument(
        "--viewport-only",
        action="store_true",
        help="capture the visible area, not the whole page",
    )
    return parser.parse_args(argv)


def main(argv: Sequence[str] | None = None) -> int:
    args = parse_args(argv)
    if args.list:
        for scenario in SCENARIOS:
            print(f"{scenario.name:22s} {scenario.description}")
        return 0

    chosen = select_scenarios(SCENARIOS, args.only)
    if not chosen:
        print(f"No state matches {args.only}. Use --list to see the names.")
        return 2
    viewports = list(VIEWPORTS) if args.viewport == "both" else [args.viewport]
    base_day: date = args.today or date.today()
    args.out.mkdir(parents=True, exist_ok=True)

    failures: list[str] = []
    with serving_frontend() as frontend_url, sync_playwright() as playwright:
        browser = playwright.chromium.launch()
        needs_backend = any(scenario.signed_in for scenario in chosen)
        with running_backend() if needs_backend else _no_backend() as account:
            for scenario in chosen:
                for viewport in viewports:
                    try:
                        path = capture(
                            browser,
                            scenario,
                            viewport,
                            frontend_url,
                            base_day,
                            account,
                            args.out,
                            not args.viewport_only,
                        )
                        print(path)
                    except PlaywrightError as error:
                        failures.append(
                            f"{scenario.name} ({viewport}): {str(error).splitlines()[0]}"
                        )
        browser.close()

    for failure in failures:
        print(f"FAILED {failure}")
    return 1 if failures else 0


@contextmanager
def _no_backend() -> Generator[None]:
    yield None


if __name__ == "__main__":
    raise SystemExit(main())
