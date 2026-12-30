"""
E2E tests for the frontend using Playwright.
Tests the actual HTML/JS/CSS in a real browser.
"""

import functools
import http.server
import os
import re
import secrets
import sqlite3
import threading
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import pytest
from playwright.sync_api import Page, expect

from app.main import create_app
from app.sqlite_storage import SqliteStorage

# Automatic push may already have uploaded by the time "Sync to Cloud" is pressed.
UPLOAD_DONE = re.compile("Synced|Nothing new to sync")

# Opening the app already pulls, so "Sync from Cloud" may find nothing left to do.
DOWNLOAD_DONE = re.compile("Synced|Already in sync")


class ParallelHTTPServer(http.server.ThreadingHTTPServer):
    """Serve concurrent requests with a deep backlog.

    The browser fetches the app's ES modules in parallel; a single-threaded server with
    the default backlog of 5 resets some of those connections, so `app.js` never runs.
    """

    request_queue_size = 128


class FrontendServer(threading.Thread):
    """Serve frontend files on a dynamically assigned port."""

    def __init__(self):
        super().__init__(daemon=True)
        self.frontend_dir = Path(__file__).parent.parent.parent / "frontend"
        self.httpd = None
        self.port: int = 0
        self._server_ready = threading.Event()

    def run(self):
        """Start HTTP server serving the frontend directory."""
        handler = functools.partial(
            http.server.SimpleHTTPRequestHandler,
            directory=str(self.frontend_dir),
        )
        self.httpd = ParallelHTTPServer(("127.0.0.1", 0), handler)
        self.port = self.httpd.server_address[1]
        self._server_ready.set()
        self.httpd.serve_forever()

    def wait_until_started(self, timeout: float = 5.0) -> bool:
        """Wait until the server socket is bound and ready."""
        return self._server_ready.wait(timeout)

    def shutdown(self):
        """Stop the server."""
        if self.httpd:
            self.httpd.shutdown()
            self.httpd.server_close()


class BackendServer(threading.Thread):
    """Run the Flask backend on a dynamically assigned port."""

    def __init__(self, db_file: Path):
        super().__init__(daemon=True)
        self.db_file = db_file
        self.server = None
        self.port: int = 0
        self._server_ready = threading.Event()

    def run(self):
        """Start Flask server."""
        try:
            from werkzeug.serving import make_server

            app = create_app(self.db_file)
            app.config["TESTING"] = True

            self.server = make_server("127.0.0.1", 0, app, threaded=True)
            self.port = self.server.port
            self._server_ready.set()
            self.server.serve_forever()
        except OSError as e:
            print(f"Backend server failed to start: {e}")
            self._server_ready.set()  # Signal even on failure so we don't hang

    def wait_until_started(self, timeout=5):
        """Wait for server to start."""
        return self._server_ready.wait(timeout)

    def shutdown(self):
        """Stop the server."""
        if self.server:
            self.server.shutdown()


def open_sync_card(page: Page) -> None:
    """Expand the collapsed-by-default Cloud Sync card."""
    page.locator("#sync-card > summary").click()


def seed_signed_in_account(db_file: Path, code: str) -> str:
    """Create an account directly in the backend's database and return a valid token for it."""
    token = secrets.token_hex(32)
    storage = SqliteStorage(db_file)
    try:
        now = datetime.now(UTC).isoformat()
        storage.upsert_code({"code": code, "created_at": now})
        storage.add_hashed_token(code, token, now)
    finally:
        storage.close()
    return token


def stored_work_events(db_file: Path, code: str) -> list:
    storage = SqliteStorage(db_file)
    try:
        return list(storage.get_work_events(code))
    finally:
        storage.close()


def stored_asthma_event_count(db_file: Path) -> int:
    with sqlite3.connect(db_file) as conn:
        return conn.execute("SELECT COUNT(*) FROM asthma_events").fetchone()[0]


@pytest.fixture(scope="module")
def frontend_url():
    """Start a server for the frontend files."""
    server = FrontendServer()
    server.start()

    if not server.wait_until_started(timeout=5):
        raise RuntimeError("Frontend server failed to start")

    url = f"http://localhost:{server.port}"
    yield url

    server.shutdown()


@pytest.fixture(scope="module")
def backend_url(tmp_path_factory):
    """Start a backend server for E2E tests."""
    import time

    import requests

    # Allow all origins so CORS is not a concern in tests
    os.environ["ALLOWED_ORIGINS"] = "*"

    if "PRODUCTION" in os.environ:
        del os.environ["PRODUCTION"]

    tmp_path = tmp_path_factory.mktemp("backend_data")
    db_file = tmp_path / "data.db"

    server = BackendServer(db_file)
    server.start()

    if not server.wait_until_started(timeout=5):
        raise RuntimeError("Backend server failed to start")

    url = f"http://localhost:{server.port}"

    # Verify server is responding
    max_retries = 15
    for i in range(max_retries):
        try:
            response = requests.post(f"{url}/generate-code", timeout=2)
            if response.status_code in [200, 429]:
                break
        except requests.exceptions.ConnectionError:
            if i < max_retries - 1:
                time.sleep(0.3)
                continue
            raise RuntimeError(f"Backend server not responding on {url}")

    yield url, db_file

    server.shutdown()


@pytest.fixture()
def client(tmp_path: Path):
    """Create a test client for the backend API."""
    db_file = tmp_path / "data.db"
    app = create_app(db_file)
    app.config["TESTING"] = True
    with app.test_client() as test_client:
        yield test_client


def test_frontend_loads(page: Page, frontend_url: str):
    """Test that the frontend loads and displays the main UI."""
    page.goto(frontend_url)

    # Check that the main heading is present
    expect(page.locator(".header-title")).to_contain_text("Asthma Medicine Tracker")


@pytest.mark.parametrize(
    ("medicine", "date_id", "increment_id", "save_id", "entries_id", "counter_id"),
    [
        ("asthma", "usage-date", "increment", "save", "entries", "count"),
        (
            "ritalin",
            "ritalin-date",
            "ritalin-increment",
            "ritalin-save",
            "ritalin-entries",
            "ritalin-count",
        ),
    ],
)
def test_edit_entry_to_zero_removes_only_that_entry(
    page: Page,
    frontend_url: str,
    medicine: str,
    date_id: str,
    increment_id: str,
    save_id: str,
    entries_id: str,
    counter_id: str,
):
    yesterday = (date.today() - timedelta(days=1)).isoformat()
    page.goto(frontend_url)
    tab = page.locator(f'[data-tab="{medicine}"]')
    tab.click()
    page.locator(f"#{date_id}").fill(yesterday)
    increment = page.locator(f"#{increment_id}")
    save = page.locator(f"#{save_id}")
    increment.click()
    increment.click()
    save.click()
    increment.click()
    save.click()

    # Reselect the date to load its saved total into the counter.
    page.locator(f"#{date_id}").fill(date.today().isoformat())
    page.locator(f"#{date_id}").fill(yesterday)
    counter = page.locator(f"#{counter_id}")
    expect(counter).to_have_text("3")

    edits = page.locator(f"#{entries_id}").get_by_role(
        "button", name="Edit", exact=True
    )
    expect(edits).to_have_count(2)
    count = page.locator(f"#edit-{medicine}-count")
    for edit in edits.all():
        edit.click()
        if count.input_value() == "2":
            break
        page.locator(f"#edit-{medicine}-cancel").click()
    expect(count).to_have_value("2")
    count.fill("0")
    page.locator(f"#edit-{medicine}-save").click()

    expect(edits).to_have_count(1)
    expect(counter).to_have_text("1")
    page.reload()
    tab.click()
    expect(edits).to_have_count(1)
    edits.click()
    expect(page.locator(f"#edit-{medicine}-date")).to_have_value(yesterday)
    expect(count).to_have_value("1")


@pytest.mark.parametrize("medicine", ["asthma", "ritalin"])
def test_history_paginates_whole_days(page: Page, frontend_url: str, medicine: str):
    page.set_viewport_size({"width": 375, "height": 800})
    dates = [date(2026, 1, day).isoformat() for day in range(1, 12)]
    newest_ten = list(reversed(dates[1:]))
    events = [
        {
            "id": str(i), "date": day, "timestamp": f"{day}T12:00:00Z", "count": 1,
            **({"type": "spray", "preventive": False} if medicine == "asthma" else {}),
        }
        for i, day in enumerate([*dates, dates[0]])
    ]
    page.goto(frontend_url)
    page.evaluate(
        "([key, events]) => localStorage.setItem(key, JSON.stringify(events))",
        [f"{medicine}-usage-entries", events],
    )
    page.reload()
    page.locator(f'[data-tab="{medicine}"]').click()
    panel = page.locator(f'[data-panel="{medicine}"]')
    nav = panel.get_by_role("navigation")
    newer = nav.get_by_role("button", name="Newer")
    older = nav.get_by_role("button", name="Older")
    rows = panel.locator(".entry .date")
    expect(rows).to_have_text(newest_ten)
    expect(nav).to_contain_text("Page 1 of 2")
    expect(newer).to_be_disabled()
    assert older.evaluate("el => el.getBoundingClientRect().right <= window.innerWidth")

    older.click()
    expect(rows).to_have_text([dates[0]])
    expect(older).to_be_disabled()
    expect(panel.locator(".entry-subrow")).to_have_count(2)
    panel.get_by_role("button", name="Edit", exact=True).first.click()
    page.locator(f"#edit-{medicine}-count").fill("3")
    page.locator(f"#edit-{medicine}-save").click()
    expect(nav).to_contain_text("Page 2 of 2")
    expect(panel.locator(".entry .count")).to_contain_text("4 doses")

    newer.click()
    expect(rows).to_have_text(newest_ten)
    older.click()
    panel.get_by_role("button", name="Delete", exact=True).click()
    expect(nav).to_be_hidden()
    expect(rows).to_have_text(newest_ten)


def test_medicine_type_selector(page: Page, frontend_url: str):
    """Test that medicine type buttons work."""
    page.goto(frontend_url)

    asthma_panel = page.locator('div[data-panel="asthma"]')

    # Initially, Ventoline should be active (default)
    ventoline_btn = asthma_panel.locator('button[data-type="ventoline"]')
    spray_btn = asthma_panel.locator('button[data-type="spray"]')

    expect(ventoline_btn).to_have_class("medicine-type active")

    # Click spray button
    spray_btn.click()

    # Now spray should be active
    expect(spray_btn).to_have_class("medicine-type active")
    expect(ventoline_btn).to_have_class("medicine-type")


def test_counter_increment_decrement(page: Page, frontend_url: str):
    """Test that the counter increments and decrements."""
    page.goto(frontend_url)

    counter = page.locator("#count")
    increment_btn = page.locator("#increment")
    decrement_btn = page.locator("#decrement")

    # Initial count should be 0
    expect(counter).to_have_text("0")

    # Click increment 3 times
    increment_btn.click()
    expect(counter).to_have_text("1")

    increment_btn.click()
    expect(counter).to_have_text("2")

    increment_btn.click()
    expect(counter).to_have_text("3")

    # Click decrement
    decrement_btn.click()
    expect(counter).to_have_text("2")

    # Decrement should not go below 0
    decrement_btn.click()
    decrement_btn.click()
    decrement_btn.click()
    expect(counter).to_have_text("0")


def test_save_and_display_entry(page: Page, frontend_url: str):
    """Test saving an entry and seeing it in history."""
    page.goto(frontend_url)

    # Set counter to 2
    increment_btn = page.locator("#increment")
    increment_btn.click()
    increment_btn.click()

    # Save
    save_btn = page.locator("#save")
    save_btn.click()

    # Toast should appear
    toast = page.locator("#toast")
    expect(toast).to_have_class("show")
    expect(toast).to_contain_text("Saved")

    # Entry should appear in history
    # Wait for toast to disappear
    page.wait_for_timeout(2000)

    # Check that an entry exists
    entries = page.locator(".entry")
    expect(entries).to_have_count(1)

    # Entry should show "2 doses (Ventoline: 2)"
    entry_text = entries.first.locator(".count").text_content()
    assert entry_text is not None
    assert "2 doses" in entry_text
    assert "Ventoline: 2" in entry_text


def test_switching_medicine_type_changes_counter(page: Page, frontend_url: str):
    """Test that switching medicine type shows the correct count for each type."""
    page.goto(frontend_url)

    asthma_panel = page.locator('div[data-panel="asthma"]')
    counter = page.locator("#count")
    increment_btn = page.locator("#increment")
    save_btn = page.locator("#save")
    spray_btn = asthma_panel.locator('button[data-type="spray"]')
    ventoline_btn = asthma_panel.locator('button[data-type="ventoline"]')

    # Ventoline is selected by default
    # Increment to 2
    increment_btn.click()
    increment_btn.click()
    expect(counter).to_have_text("2")

    # Save
    save_btn.click()
    page.wait_for_timeout(500)

    # Switch to Spray
    spray_btn.click()

    # Counter should reset to 0 (no spray entries for today)
    expect(counter).to_have_text("0")

    # Increment spray
    increment_btn.click()
    expect(counter).to_have_text("1")

    # Save spray
    save_btn.click()
    page.wait_for_timeout(500)

    # Switch back to Ventoline
    ventoline_btn.click()

    # Should show 2 (the ventoline count we saved)
    expect(counter).to_have_text("2")

    # Check history shows both
    entry_text = page.locator(".entry").first.locator(".count").text_content()
    assert entry_text is not None
    assert "3 doses" in entry_text  # 2 ventoline + 1 spray = 3 total
    assert "Spray: 1" in entry_text
    assert "Ventoline: 2" in entry_text


def test_delete_entry(page: Page, frontend_url: str):
    """Test deleting an entry from history."""
    page.goto(frontend_url)

    # Create an entry
    increment_btn = page.locator("#increment")
    increment_btn.click()

    save_btn = page.locator("#save")
    save_btn.click()
    page.wait_for_timeout(500)

    # Entry should exist
    entries = page.locator(".entry")
    expect(entries).to_have_count(1)

    # Click delete button
    delete_btn = entries.first.locator("button.ghost")
    delete_btn.click()

    # Entry should be removed
    expect(page.locator("#entries")).to_contain_text("No history yet")


def test_reset_day(page: Page, frontend_url: str):
    """Test resetting the counter for the current day."""
    page.goto(frontend_url)

    counter = page.locator("#count")
    increment_btn = page.locator("#increment")
    save_btn = page.locator("#save")
    reset_btn = page.locator("#reset-day")

    # Set counter to 5
    for _ in range(5):
        increment_btn.click()

    expect(counter).to_have_text("5")

    # Save
    save_btn.click()
    page.wait_for_timeout(500)

    # Reset day
    reset_btn.click()

    # Counter should be 0
    expect(counter).to_have_text("0")

    # Toast should show "Reset for day"
    toast = page.locator("#toast")
    expect(toast).to_contain_text("Reset for day")


def test_ui_elements_present(page: Page, frontend_url: str):
    """Test that all main UI elements are present."""
    page.goto(frontend_url)

    # Date picker
    expect(page.locator("#usage-date")).to_be_visible()

    asthma_panel = page.locator('div[data-panel="asthma"]')

    # Medicine type buttons
    expect(asthma_panel.locator('button[data-type="spray"]')).to_be_visible()
    expect(asthma_panel.locator('button[data-type="ventoline"]')).to_be_visible()

    # Counter controls
    expect(page.locator("#decrement")).to_be_visible()
    expect(page.locator("#count")).to_be_visible()
    expect(page.locator("#increment")).to_be_visible()

    # Action buttons
    expect(page.locator("#save")).to_be_visible()
    expect(page.locator("#reset-day")).to_be_visible()
    expect(page.locator("#export")).to_be_visible()

    # History section
    expect(page.locator("#entries")).to_be_visible()


def test_sync_setup_ui_elements_present(page: Page, frontend_url: str):
    """Test that sync setup UI elements are present."""
    page.goto(frontend_url)
    open_sync_card(page)

    # Sync status section
    expect(page.locator("#sync-status")).to_be_visible()
    expect(page.locator("#sync-status-text")).to_be_visible()
    expect(page.locator(".status-dot")).to_be_visible()

    # Initially should show "Not configured"
    expect(page.locator("#sync-status-text")).to_contain_text("Not configured")

    # Sync setup section should be visible
    expect(page.locator("#sync-setup")).to_be_visible()

    # Setup buttons and inputs
    expect(page.locator("#generate-code")).to_be_visible()
    expect(page.locator("#code-input")).to_be_visible()
    expect(page.locator("#complete-setup")).to_be_visible()

    # Configured section should be hidden initially
    expect(page.locator("#sync-configured")).not_to_be_visible()


@pytest.mark.parametrize(
    ("status", "expected"),
    [
        (200, "Connected"),
        (401, "Session expired"),
        (503, "Connection unavailable"),
        (0, "Connection unavailable"),
    ],
)
def test_startup_checks_saved_token(
    page: Page, frontend_url: str, status: int, expected: str
):
    def respond(route):
        if status == 0:
            route.abort()
            return
        route.fulfill(
            status=200 if route.request.method == "OPTIONS" else status,
            json={"code": "ABC123"},
            headers={
                "Access-Control-Allow-Origin": "*",
                "Access-Control-Allow-Headers": "authorization",
            },
        )

    page.route("**/code", respond)
    page.goto(frontend_url)
    open_sync_card(page)
    page.evaluate("localStorage.setItem('asthma-auth-token', 'saved-token')")
    page.reload()
    open_sync_card(page)
    expect(page.locator("#sync-status-text")).to_have_text(
        expected if status != 401 else "Session expired — reconnect"
    )
    assert page.evaluate("localStorage.getItem('asthma-auth-token')") == "saved-token"
    if status == 401:
        expect(page.locator("#sync-setup")).to_be_visible()


def test_passkey_register_and_sign_in_in_browser(
    page: Page, frontend_url: str, tmp_path: Path
):
    from werkzeug.serving import make_server

    app = create_app(tmp_path / "data.db")
    app.config.update(
        TESTING=True, WEBAUTHN_RP_ID="localhost", WEBAUTHN_ORIGIN=frontend_url
    )
    with app.test_client() as client:
        code = client.post("/generate-code").get_json()["code"]
        token = client.post("/generate-token", json={"code": code}).get_json()["token"]
    server = make_server("127.0.0.1", 0, app, threaded=True)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        cdp = page.context.new_cdp_session(page)
        cdp.send("WebAuthn.enable")
        cdp.send(
            "WebAuthn.addVirtualAuthenticator",
            {
                "options": {
                    "protocol": "ctap2",
                    "transport": "internal",
                    "hasResidentKey": True,
                    "hasUserVerification": True,
                    "isUserVerified": True,
                }
            },
        )
        page.add_init_script(f"window.backendUrl = 'http://localhost:{server.port}'")
        page.goto(frontend_url)
        open_sync_card(page)
        page.evaluate(
            "token => localStorage.setItem('asthma-auth-token', token)", token
        )
        page.reload()
        open_sync_card(page)
        expect(page.locator("#sync-status-text")).to_have_text("Connected")
        page.locator("#passkey-details summary").click()
        expect(page.locator("#passkey-list-status")).to_have_text("No passkeys yet.")
        page.locator("#passkey-label").fill("Phone")
        page.locator("#passkey-register").click()
        expect(page.locator("#toast")).to_contain_text("Passkey set up")
        expect(page.locator("#passkey-list")).to_contain_text("Phone")
        page.once("dialog", lambda dialog: dialog.accept("Laptop"))
        page.get_by_role("button", name="Rename Phone").click()
        expect(page.locator("#passkey-list")).to_contain_text("Laptop")
        page.get_by_text("Recovery codes", exact=True).click()
        page.locator("#recovery-generate").click()
        expect(page.locator("#recovery-codes")).not_to_be_empty()
        recovery_codes = page.locator("#recovery-codes").inner_text().splitlines()
        assert len(recovery_codes) == 10
        page.locator("#recovery-confirm").click()
        expect(page.locator("#recovery-pending")).to_be_hidden()
        assert page.locator("#recovery-codes").inner_text() == ""
        page.once("dialog", lambda dialog: dialog.accept())
        page.locator("#disconnect-sync").click()
        expect(page.locator("#sync-status-text")).to_have_text("Not configured")
        page.locator("#recovery-input").fill(recovery_codes[0])
        page.locator("#recovery-sign-in").click()
        expect(page.locator("#sync-status-text")).to_have_text("Connected")
        assert page.locator("#recovery-input").input_value() == ""
        page.once("dialog", lambda dialog: dialog.accept())
        page.locator("#disconnect-sync").click()
        expect(page.locator("#sync-status-text")).to_have_text("Not configured")
        page.locator("#passkey-sign-in").click()
        expect(page.locator("#sync-status-text")).to_have_text("Connected")
        new_token = page.evaluate("localStorage.getItem('asthma-auth-token')")
        assert new_token and new_token != token
        with app.test_client() as client:
            for value in (token, new_token):
                assert (
                    client.get(
                        "/code", headers={"Authorization": f"Bearer {value}"}
                    ).get_json()["code"]
                    == code
                )
        page.locator("#sessions-details summary").click()
        current = page.locator("#sessions-list li").filter(has_text="this session")
        expect(current).to_have_count(1)
        page.once("dialog", lambda dialog: dialog.accept())
        current.get_by_role("button", name="Revoke", exact=False).click()
        expect(page.locator("#sync-status-text")).to_have_text("Not configured")
        page.locator("#passkey-sign-in").click()
        expect(page.locator("#sync-status-text")).to_have_text("Connected")
        if not page.locator("#passkey-details").evaluate("el => el.open"):
            page.locator("#passkey-details summary").click()
        expect(page.get_by_role("button", name="Remove Laptop")).to_be_visible()
        page.once("dialog", lambda dialog: dialog.accept())
        page.get_by_role("button", name="Remove Laptop").click()
        expect(page.locator("#passkey-list-status")).to_have_text("No passkeys yet.")
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)


def test_cancelled_passkey_sign_in_keeps_local_data(page: Page, frontend_url: str):
    page.add_init_script(
        """navigator.credentials.get = () => Promise.reject(new DOMException('Cancelled', 'NotAllowedError'))"""
    )
    page.route(
        "**/passkeys/login/options",
        lambda route: route.fulfill(
            status=200,
            json={
                "challenge_id": "id",
                "options": {"challenge": "AQID", "rpId": "localhost"},
            },
            headers={
                "Access-Control-Allow-Origin": "*",
                "Access-Control-Allow-Headers": "content-type",
            },
        ),
    )
    page.goto(frontend_url)
    open_sync_card(page)
    page.evaluate("localStorage.setItem('asthma-usage-entries', '[]')")
    page.locator("#passkey-sign-in").click()
    expect(page.locator("#toast")).to_contain_text("Could not sign in")
    assert page.evaluate("localStorage.getItem('asthma-usage-entries')") == "[]"
    assert page.evaluate("localStorage.getItem('asthma-auth-token')") is None


def test_sync_token_storage_in_localstorage(page: Page, frontend_url: str):
    """Test that token storage and retrieval works via localStorage."""
    page.route(
        "**/code",
        lambda route: route.fulfill(
            status=200,
            json={"code": "ABC123"},
            headers={
                "Access-Control-Allow-Origin": "*",
                "Access-Control-Allow-Headers": "authorization",
            },
        ),
    )
    page.goto(frontend_url)
    open_sync_card(page)

    # Clear any existing token
    page.evaluate("localStorage.removeItem('asthma-auth-token')")
    page.reload()
    open_sync_card(page)

    # Verify no token initially
    has_token = page.evaluate(
        "() => localStorage.getItem('asthma-auth-token') !== null"
    )
    assert has_token is False

    # Verify UI shows "Not configured"
    expect(page.locator("#sync-status-text")).to_contain_text("Not configured")

    # Simulate storing a token (as the backend integration would do)
    test_token = "test-token-123456789abcdef"
    page.evaluate(f"localStorage.setItem('asthma-auth-token', '{test_token}')")
    page.reload()
    open_sync_card(page)

    # Verify token is stored
    stored_token = page.evaluate("localStorage.getItem('asthma-auth-token')")
    assert stored_token == test_token

    # Verify UI updates to show "Connected"
    expect(page.locator("#sync-status-text")).to_contain_text("Connected")

    # Verify setup section is hidden
    expect(page.locator("#sync-setup")).not_to_be_visible()

    # Verify configured section is visible
    expect(page.locator("#sync-configured")).to_be_visible()

    # Test disconnect functionality
    disconnect_btn = page.locator("#disconnect-sync")
    expect(disconnect_btn).to_be_visible()

    # Handle confirmation dialog
    page.once("dialog", lambda dialog: dialog.accept())
    disconnect_btn.click()

    # Wait for UI to update
    page.wait_for_timeout(500)

    # Verify token is cleared
    has_token_after = page.evaluate(
        "() => localStorage.getItem('asthma-auth-token') !== null"
    )
    assert has_token_after is False

    # Verify UI shows "Not configured" again
    expect(page.locator("#sync-status-text")).to_contain_text("Not configured")


def test_sync_token_flow_with_backend(page: Page, frontend_url: str, backend_url):
    """Test the complete sync setup flow: generate code, exchange for token."""
    # backend_url fixture ensures backend server is running
    backend_base_url, _ = backend_url

    # Override backendUrl in the frontend to point to test backend
    page.add_init_script(f"window.backendUrl = '{backend_base_url}';")

    page.goto(frontend_url)

    open_sync_card(page)

    # Clear any existing token from localStorage
    page.evaluate("localStorage.removeItem('asthma-auth-token')")
    page.reload()
    open_sync_card(page)

    # Initially not configured
    expect(page.locator("#sync-status-text")).to_contain_text("Not configured")

    # Step 1: Click "Generate Code" button in the UI
    generate_btn = page.locator("#generate-code")
    generate_btn.click()

    # Wait for code to be generated and displayed
    page.wait_for_timeout(2000)

    # Verify code is displayed
    code_display = page.locator("#generated-code")
    expect(code_display).to_be_visible()

    # Get the code from the display
    code = code_display.text_content()
    assert code is not None
    assert len(code.strip()) == 6

    # Step 2: Enter the code in the input field
    code_input = page.locator("#code-input")
    code_input.fill(code)

    # Step 3: Click "Complete Setup"
    complete_btn = page.locator("#complete-setup")
    complete_btn.click()

    # Wait for the API call to complete and UI to update
    page.wait_for_timeout(1000)

    # Step 4: Verify token is stored in localStorage
    token = page.evaluate("localStorage.getItem('asthma-auth-token')")
    assert token is not None
    assert len(token) > 0

    # Step 5: Verify UI shows "Connected"
    expect(page.locator("#sync-status-text")).to_contain_text("Connected")

    # Step 6: Verify status dot has connected class
    expect(page.locator(".status-dot")).to_have_class("status-dot connected")

    # Step 7: Verify sync setup section is hidden
    expect(page.locator("#sync-setup")).not_to_be_visible()

    # Step 8: Verify configured section is visible
    expect(page.locator("#sync-configured")).to_be_visible()

    # Step 9: Test disconnect functionality
    disconnect_btn = page.locator("#disconnect-sync")
    expect(disconnect_btn).to_be_visible()

    # Handle the confirmation dialog
    page.once("dialog", lambda dialog: dialog.accept())
    disconnect_btn.click()

    # Wait for UI to update
    page.wait_for_timeout(500)

    # Verify token is cleared
    token_after_disconnect = page.evaluate("localStorage.getItem('asthma-auth-token')")
    assert token_after_disconnect is None

    # Verify UI shows "Not configured" again
    expect(page.locator("#sync-status-text")).to_contain_text("Not configured")

    # Verify setup section is visible again
    expect(page.locator("#sync-setup")).to_be_visible()


def test_sync_token_persists_across_reload(page: Page, frontend_url: str, backend_url):
    """Test that stored token persists across page reload."""
    backend_base_url, _ = backend_url
    page.add_init_script(f"window.backendUrl = '{backend_base_url}';")
    page.goto(frontend_url)
    open_sync_card(page)

    # Clear any existing token
    page.evaluate("localStorage.removeItem('asthma-auth-token')")
    page.reload()
    open_sync_card(page)

    # Generate code via UI
    generate_btn = page.locator("#generate-code")
    generate_btn.click()

    # Wait for code to appear
    page.wait_for_timeout(1500)

    # Get the code
    code_display = page.locator("#generated-code")
    code = code_display.text_content()
    assert code is not None

    # Enter code
    code_input = page.locator("#code-input")
    code_input.fill(code)

    complete_btn = page.locator("#complete-setup")
    complete_btn.click()

    # Wait for setup to complete
    page.wait_for_timeout(1000)

    # Verify connected
    expect(page.locator("#sync-status-text")).to_contain_text("Connected")

    # Reload the page
    page.reload()
    open_sync_card(page)

    # After reload, should still show connected
    expect(page.locator("#sync-status-text")).to_contain_text("Connected")
    expect(page.locator("#sync-configured")).to_be_visible()
    expect(page.locator("#sync-setup")).not_to_be_visible()


def test_sync_invalid_code_shows_error(page: Page, frontend_url: str, backend_url):
    """Test that entering an invalid code shows an error message."""
    backend_base_url, _ = backend_url
    page.add_init_script(f"window.backendUrl = '{backend_base_url}';")
    page.goto(frontend_url)
    open_sync_card(page)

    # Clear any existing token
    page.evaluate("localStorage.removeItem('asthma-auth-token')")
    page.reload()
    open_sync_card(page)

    # Enter invalid code (6 characters)
    code_input = page.locator("#code-input")
    code_input.fill("XXXXXX")

    # Click complete setup
    complete_btn = page.locator("#complete-setup")
    complete_btn.click()

    # Wait for API call to complete
    page.wait_for_timeout(1000)

    # Toast should show error
    toast = page.locator("#toast")
    expect(toast).to_have_class("show")
    expect(toast).to_contain_text("Invalid code")

    # Should still be not configured
    expect(page.locator("#sync-status-text")).to_contain_text("Not configured")


def test_sync_to_cloud_functionality(page: Page, frontend_url: str, backend_url):
    """Test syncing entries to the cloud."""
    backend_base_url, db_file = backend_url
    page.add_init_script(f"window.backendUrl = '{backend_base_url}';")
    page.goto(frontend_url)
    open_sync_card(page)

    # Clear local storage
    page.evaluate("localStorage.clear()")
    page.reload()
    open_sync_card(page)

    # Sync button should be hidden when not configured
    sync_btn = page.locator("#sync-to-cloud")
    expect(sync_btn).not_to_be_visible()

    # Set up sync
    generate_btn = page.locator("#generate-code")
    generate_btn.click()
    page.wait_for_timeout(2000)

    code_display = page.locator("#generated-code")
    expect(code_display).to_be_visible()
    code = code_display.text_content()
    assert code is not None

    code_input = page.locator("#code-input")
    code_input.fill(code)

    complete_btn = page.locator("#complete-setup")
    complete_btn.click()
    page.wait_for_timeout(2000)

    # Sync button should now be visible
    expect(sync_btn).to_be_visible()

    # Create some entries
    increment_btn = page.locator("#increment")
    save_btn = page.locator("#save")

    # Save entry 1
    increment_btn.click()
    increment_btn.click()
    save_btn.click()
    page.wait_for_timeout(500)

    # Change date and save entry 2
    page.evaluate(
        "document.getElementById('usage-date').valueAsDate = new Date('2026-02-09')"
    )
    page.locator("#increment").click()
    save_btn.click()
    page.wait_for_timeout(500)

    # Verify entries exist locally
    entries = page.locator(".entry")
    expect(entries).to_have_count(2)

    # Click sync button
    sync_btn.click()

    # Wait for toast to appear and verify it
    toast = page.locator("#toast")
    expect(toast).to_contain_text(UPLOAD_DONE, timeout=5000)

    # Wait for sync to complete
    page.wait_for_timeout(2000)

    # Verify data was saved to backend
    # Should have 2 events synced
    assert stored_asthma_event_count(db_file) >= 2


def test_sync_from_cloud_downloads_entries(page: Page, frontend_url: str, backend_url):
    """Test syncing down entries from cloud to frontend."""
    backend_base_url, _db_file = backend_url
    page.add_init_script(f"window.backendUrl = '{backend_base_url}';")
    page.goto(frontend_url)
    open_sync_card(page)

    # Clear local storage
    page.evaluate("localStorage.clear()")
    page.reload()
    open_sync_card(page)

    # Set up sync (generate code and token)
    generate_btn = page.locator("#generate-code")
    generate_btn.click()
    page.wait_for_timeout(2000)

    code_display = page.locator("#generated-code")
    code = code_display.text_content()
    assert code is not None

    code_input = page.locator("#code-input")
    code_input.fill(code)

    complete_btn = page.locator("#complete-setup")
    complete_btn.click()
    page.wait_for_timeout(2000)

    # Verify both sync buttons are visible
    sync_from_cloud_btn = page.locator("#sync-from-cloud")
    sync_to_cloud_btn = page.locator("#sync-to-cloud")
    expect(sync_from_cloud_btn).to_be_visible()
    expect(sync_to_cloud_btn).to_be_visible()

    # Upload entry to cloud first (simulate data from another device)
    page.evaluate(
        "document.getElementById('usage-date').valueAsDate = new Date('2026-02-14')"
    )
    increment_btn = page.locator("#increment")
    increment_btn.click()
    increment_btn.click()

    save_btn = page.locator("#save")
    save_btn.click()
    page.wait_for_timeout(500)

    sync_to_cloud_btn.click()
    page.wait_for_timeout(2000)

    # Clear local storage to simulate new device
    page.evaluate("localStorage.removeItem('asthma-usage-entries')")
    page.reload()
    open_sync_card(page)

    # Opening the app already pulls the entry; the button must still work afterwards
    sync_from_cloud_btn.click()
    page.wait_for_timeout(2000)

    toast = page.locator("#toast")
    expect(toast).to_contain_text(DOWNLOAD_DONE, timeout=5000)

    # Verify entry downloaded from cloud
    entries_after = page.locator(".entry")
    expect(entries_after).to_have_count(1)

    # Verify entry data is correct
    entry = entries_after.first
    expect(entry).to_contain_text("2026-02-14")
    expect(entry).to_contain_text("2 doses")


def test_clear_local_data_removes_entries(page: Page, frontend_url: str, backend_url):
    """Clear local data button wipes entries but keeps sync token."""
    backend_base_url, db_file = backend_url
    page.add_init_script(f"window.backendUrl = '{backend_base_url}';")
    page.goto(frontend_url)
    open_sync_card(page)

    page.evaluate("localStorage.clear()")

    # Seed an account directly to avoid the rate-limited endpoint
    token = seed_signed_in_account(db_file, "CLRTEST")

    page.evaluate(f"localStorage.setItem('asthma-auth-token', '{token}')")
    page.reload()
    open_sync_card(page)

    # Save a couple of entries
    increment_btn = page.locator("#increment")
    save_btn = page.locator("#save")

    increment_btn.click()
    save_btn.click()
    page.wait_for_timeout(300)

    page.evaluate(
        "document.getElementById('usage-date').valueAsDate = new Date('2026-02-10')"
    )
    increment_btn.click()
    save_btn.click()
    page.wait_for_timeout(300)

    expect(page.locator(".entry")).to_have_count(2)

    page.evaluate(
        "localStorage.setItem('ritalin-usage-entries', JSON.stringify("
        "[{id: 'r1', date: '2026-02-10', timestamp: '2026-02-10T12:00:00.000Z', count: 1}]))"
    )

    # Click clear local data and confirm
    page.on("dialog", lambda dialog: dialog.accept())
    page.locator("#clear-local-data").click()
    page.wait_for_timeout(300)

    # Entries should be gone
    expect(page.locator(".entry")).to_have_count(0)
    assert page.evaluate("localStorage.getItem('ritalin-usage-entries')") == "[]"

    # Toast confirms the action
    expect(page.locator("#toast")).to_contain_text("Local data cleared")

    # Token should still be present (sync stays configured)
    expect(page.locator("#sync-status-text")).to_contain_text("Connected")


# --- Work hours sync ---

_WORK_EVENT_JS = "[{id: 'w1', date: '2026-02-10', timestamp: '2026-02-10T17:00:00.000Z', kind: 'worked', hours: 7.5}]"


def _connect_with_injected_token(
    page: Page, frontend_url: str, backend_url, code: str
) -> str:
    """Point the page at the test backend with a pre-issued token, avoiding the rate-limited endpoint."""
    backend_base_url, db_file = backend_url
    page.add_init_script(f"window.backendUrl = '{backend_base_url}';")
    page.goto(frontend_url)
    page.evaluate("localStorage.clear()")

    token = seed_signed_in_account(db_file, code)

    page.evaluate(f"localStorage.setItem('asthma-auth-token', '{token}')")
    return token


def test_work_events_sync_to_cloud_and_back(page: Page, frontend_url: str, backend_url):
    """A locally logged work day uploads to the cloud and downloads onto a fresh device."""
    _, db_file = backend_url
    _connect_with_injected_token(page, frontend_url, backend_url, "WORKSYNC")
    page.evaluate(
        f"localStorage.setItem('work-entries', JSON.stringify({_WORK_EVENT_JS}))"
    )
    page.reload()
    open_sync_card(page)

    page.locator("#sync-to-cloud").click()
    expect(page.locator("#toast")).to_contain_text(UPLOAD_DONE, timeout=5000)

    uploaded = stored_work_events(db_file, "WORKSYNC")
    assert [(e["id"], e["kind"], e["hours"]) for e in uploaded] == [
        ("w1", "worked", 7.5)
    ]

    page.evaluate("localStorage.removeItem('work-entries')")
    page.evaluate("localStorage.removeItem('work-synced-ids')")
    page.reload()
    open_sync_card(page)
    page.locator("#sync-from-cloud").click()
    expect(page.locator("#toast")).to_contain_text(DOWNLOAD_DONE, timeout=5000)

    restored = page.evaluate("JSON.parse(localStorage.getItem('work-entries'))")
    assert [(e["id"], e["kind"], e["hours"]) for e in restored] == [
        ("w1", "worked", 7.5)
    ]


def test_clear_local_data_removes_work_entries(
    page: Page, frontend_url: str, backend_url
):
    """Clear local data wipes work entries too."""
    _connect_with_injected_token(page, frontend_url, backend_url, "WORKCLR")
    page.evaluate(
        f"localStorage.setItem('work-entries', JSON.stringify({_WORK_EVENT_JS}))"
    )
    page.reload()
    open_sync_card(page)

    page.on("dialog", lambda dialog: dialog.accept())
    page.locator("#clear-local-data").click()
    expect(page.locator("#toast")).to_contain_text("Local data cleared")

    assert page.evaluate("localStorage.getItem('work-entries')") == "[]"


# --- Work hours tab ---


def _previous_month_dates() -> tuple[str, str, str]:
    """A mid-month Wednesday (no holidays), a Saturday, and the label of the previous month."""
    from datetime import date, timedelta

    first_of_this_month = date.today().replace(day=1)
    last_of_previous = first_of_this_month - timedelta(days=1)
    first_of_previous = last_of_previous.replace(day=1)
    wednesday = next(
        first_of_previous.replace(day=d)
        for d in range(8, 15)
        if first_of_previous.replace(day=d).weekday() == 2
    )
    saturday = next(
        first_of_previous.replace(day=d)
        for d in range(8, 15)
        if first_of_previous.replace(day=d).weekday() == 5
    )
    return (
        wednesday.isoformat(),
        saturday.isoformat(),
        last_of_previous.strftime("%B %Y"),
    )


def _open_work_tab_on_previous_month(page: Page, frontend_url: str) -> None:
    page.goto(f"{frontend_url}?tab=work")
    page.locator("#work-prev-month").click()


def test_work_tab_logs_hours_and_survives_reload(page: Page, frontend_url: str):
    """Hours typed with a decimal comma are saved for the day, shown in the total, and kept after reload."""
    wednesday, _, month_label = _previous_month_dates()
    page.goto(frontend_url)
    page.evaluate("localStorage.clear()")
    _open_work_tab_on_previous_month(page, frontend_url)
    expect(page.locator("#work-month-label")).to_have_text(month_label)

    page.locator(f".work-day[data-date='{wednesday}']").click()
    page.locator("#work-hours-input").fill("7,5")
    page.locator("#work-save").click()

    expect(page.locator(f".work-day[data-date='{wednesday}']")).to_contain_text("7.5 h")
    expect(page.locator(".work-total")).to_contain_text("7.5 h")

    _open_work_tab_on_previous_month(page, frontend_url)
    expect(page.locator(f".work-day[data-date='{wednesday}']")).to_contain_text("7.5 h")


def test_work_tab_vacation_replaces_hours_and_clear_empties_the_day(
    page: Page, frontend_url: str
):
    wednesday, _, _ = _previous_month_dates()
    page.goto(frontend_url)
    page.evaluate("localStorage.clear()")
    _open_work_tab_on_previous_month(page, frontend_url)
    row = page.locator(f".work-day[data-date='{wednesday}']")

    row.click()
    page.locator("#work-hours-input").fill("6")
    page.locator("#work-save").click()
    expect(row).to_contain_text("6.0 h")

    row.click()
    page.locator("#work-vacation").click()
    expect(row).to_contain_text("Vacation")
    expect(row).not_to_contain_text("6.0 h")

    row.click()
    page.locator("#work-clear").click()
    expect(row).not_to_contain_text("Vacation")
    expect(row).not_to_contain_text(" h")


def test_work_tab_rejects_invalid_hours(page: Page, frontend_url: str):
    wednesday, _, _ = _previous_month_dates()
    page.goto(frontend_url)
    page.evaluate("localStorage.clear()")
    _open_work_tab_on_previous_month(page, frontend_url)

    page.locator(f".work-day[data-date='{wednesday}']").click()
    page.locator("#work-hours-input").fill("25")
    page.locator("#work-save").click()

    expect(page.locator("#toast")).to_contain_text("between 0 and 24")
    expect(page.locator("#work-dialog")).to_be_visible()


def test_work_tab_cannot_mark_a_weekend_as_vacation_but_can_log_hours(
    page: Page, frontend_url: str
):
    _, saturday, _ = _previous_month_dates()
    page.goto(frontend_url)
    page.evaluate("localStorage.clear()")
    _open_work_tab_on_previous_month(page, frontend_url)
    row = page.locator(f".work-day[data-date='{saturday}']")
    expect(row).to_contain_text("Weekend")

    row.click()
    expect(page.locator("#work-vacation")).to_be_disabled()
    expect(page.locator("#work-sick")).to_be_disabled()
    page.locator("#work-hours-input").fill("5")
    page.locator("#work-save").click()

    expect(row).to_contain_text("Weekend")
    expect(row).to_contain_text("5.0 h")


def test_work_tab_saves_hours_when_enter_is_pressed(page: Page, frontend_url: str):
    """Enter in the hours field confirms the entry instead of closing the dialog and losing it."""
    wednesday, _, _ = _previous_month_dates()
    page.goto(frontend_url)
    page.evaluate("localStorage.clear()")
    _open_work_tab_on_previous_month(page, frontend_url)

    page.locator(f".work-day[data-date='{wednesday}']").click()
    page.locator("#work-hours-input").fill("7,5")
    page.locator("#work-hours-input").press("Enter")

    expect(page.locator(f".work-day[data-date='{wednesday}']")).to_contain_text("7.5 h")
    expect(page.locator("#work-dialog")).not_to_be_visible()


def test_work_tab_enter_with_invalid_hours_keeps_the_dialog_open(
    page: Page, frontend_url: str
):
    wednesday, _, _ = _previous_month_dates()
    page.goto(frontend_url)
    page.evaluate("localStorage.clear()")
    _open_work_tab_on_previous_month(page, frontend_url)

    page.locator(f".work-day[data-date='{wednesday}']").click()
    page.locator("#work-hours-input").fill("abc")
    page.locator("#work-hours-input").press("Enter")

    expect(page.locator("#work-dialog")).to_be_visible()
    assert page.evaluate("localStorage.getItem('work-entries')") is None


def test_work_edit_of_a_past_day_is_timestamped_with_the_edit_time(
    page: Page, frontend_url: str
):
    """The event timestamp is when the edit happened, so a later correction outranks an earlier entry."""
    from datetime import UTC, datetime

    wednesday, _, _ = _previous_month_dates()
    page.goto(frontend_url)
    page.evaluate("localStorage.clear()")
    _open_work_tab_on_previous_month(page, frontend_url)

    page.locator(f".work-day[data-date='{wednesday}']").click()
    page.locator("#work-hours-input").fill("7.5")
    page.locator("#work-save").click()

    stored = page.evaluate("JSON.parse(localStorage.getItem('work-entries'))")
    assert len(stored) == 1
    assert stored[0]["date"] == wednesday
    assert stored[0]["timestamp"][:10] == datetime.now(UTC).date().isoformat()
    assert stored[0]["timestamp"] != f"{wednesday}T12:00:00.000Z"


def test_marking_work_day_off_deletes_the_old_event_in_the_cloud(
    page: Page, frontend_url: str, backend_url
):
    """Replacing a synced day removes its previous event from the backend."""
    wednesday, _, _ = _previous_month_dates()
    _, db_file = backend_url
    _connect_with_injected_token(page, frontend_url, backend_url, "WORKDEL")
    _open_work_tab_on_previous_month(page, frontend_url)
    row = page.locator(f".work-day[data-date='{wednesday}']")

    row.click()
    page.locator("#work-hours-input").fill("7.5")
    page.locator("#work-save").click()
    open_sync_card(page)
    page.locator("#sync-to-cloud").click()
    expect(page.locator("#toast")).to_contain_text(UPLOAD_DONE, timeout=5000)

    row.click()
    page.locator("#work-vacation").click()
    expect(row).to_contain_text("Vacation")
    page.locator("#sync-to-cloud").click()
    expect(page.locator("#toast")).to_contain_text(UPLOAD_DONE, timeout=5000)

    stored = stored_work_events(db_file, "WORKDEL")
    assert [(e["date"], e["kind"], e["hours"]) for e in stored] == [
        (wednesday, "vacation", 0)
    ]


# --- Migration tests ---


def test_v2_migration_converts_old_date_keyed_format(page: Page, frontend_url: str):
    """Old date-keyed object is converted to event array and displayed correctly."""
    page.goto(frontend_url)
    page.evaluate("localStorage.clear()")

    # Inject old-format data (date-keyed object)
    old_data = '{"2026-01-10": {"spray": 2, "ventoline": 1}}'
    page.evaluate(f"localStorage.setItem('asthma-usage-entries', '{old_data}')")
    page.reload()

    entries = page.locator(".entry")
    expect(entries).to_have_count(1)
    expect(entries.first).to_contain_text("2026-01-10")
    expect(entries.first).to_contain_text("3 doses")
    expect(entries.first).to_contain_text("Spray: 2")
    expect(entries.first).to_contain_text("Ventoline: 1")


def test_v2_migration_converts_old_number_format(page: Page, frontend_url: str):
    """Very old number-only format is converted: number treated as ventoline."""
    page.goto(frontend_url)
    page.evaluate("localStorage.clear()")

    old_data = '{"2026-01-15": 3}'
    page.evaluate(f"localStorage.setItem('asthma-usage-entries', '{old_data}')")
    page.reload()

    entries = page.locator(".entry")
    expect(entries).to_have_count(1)
    expect(entries.first).to_contain_text("3 doses")
    expect(entries.first).to_contain_text("Ventoline: 3")


def test_v2_migration_only_runs_once(page: Page, frontend_url: str):
    """Migration is idempotent: running it again does not duplicate events."""
    page.goto(frontend_url)
    page.evaluate("localStorage.clear()")

    old_data = '{"2026-01-20": {"spray": 0, "ventoline": 2}}'
    page.evaluate(f"localStorage.setItem('asthma-usage-entries', '{old_data}')")
    page.reload()

    # Reload a second time — migration should not run again
    page.reload()

    entries = page.locator(".entry")
    expect(entries).to_have_count(1)
    expect(entries.first).to_contain_text("2 doses")


def test_v2_migration_stores_data_as_array(page: Page, frontend_url: str):
    """After migration, localStorage contains a JSON array."""
    page.goto(frontend_url)
    page.evaluate("localStorage.clear()")

    old_data = '{"2026-01-25": {"spray": 1, "ventoline": 0}}'
    page.evaluate(f"localStorage.setItem('asthma-usage-entries', '{old_data}')")
    page.reload()

    raw = page.evaluate("localStorage.getItem('asthma-usage-entries')")
    import json

    parsed = json.loads(raw)
    assert isinstance(parsed, list)
    assert len(parsed) == 1
    event = parsed[0]
    assert event["type"] == "spray"
    assert event["count"] == 1
    assert event["date"] == "2026-01-25"
    assert "id" in event
    assert "timestamp" in event


def test_ritalin_counter_resets_to_zero_after_save(page: Page, frontend_url: str):
    """Saving a Ritalin dose resets the counter to 0, not to the running daily total.

    Regression test: the counter previously showed the daily total on init/date-change,
    so a second save would record the wrong count and inflate the total.
    """
    page.goto(frontend_url)
    page.evaluate("localStorage.clear()")
    page.reload()

    # Navigate to Ritalin tab
    page.locator(".tab[data-tab='ritalin']").click()

    counter = page.locator("#ritalin-count")
    inc_btn = page.locator("#ritalin-increment")
    save_btn = page.locator("#ritalin-save")

    # First save: log 2 doses
    inc_btn.click()
    inc_btn.click()
    expect(counter).to_have_text("2")
    save_btn.click()
    page.wait_for_timeout(300)

    # Counter must reset to 0, not remain at 2
    expect(counter).to_have_text("0")

    # Second save: log 1 more dose
    inc_btn.click()
    expect(counter).to_have_text("1")
    save_btn.click()
    page.wait_for_timeout(300)

    # Total in history should be 3 (2 + 1), not inflated
    entry = page.locator("#ritalin-entries .entry").first
    expect(entry).to_contain_text("3 doses")


def test_existing_event_array_is_not_modified_by_migration(
    page: Page, frontend_url: str
):
    """Data already in event-array format passes through migration unchanged."""
    page.goto(frontend_url)
    page.evaluate("localStorage.clear()")

    # Pre-set the migration flag to simulate already-migrated state
    page.evaluate("localStorage.setItem('asthma-migrated-v2', 'true')")

    import json

    existing_events = json.dumps(
        [
            {
                "id": "test-id-1",
                "date": "2026-01-30",
                "timestamp": "2026-01-30T10:00:00.000Z",
                "type": "ventoline",
                "count": 2,
                "preventive": False,
            }
        ]
    )
    page.evaluate(f"localStorage.setItem('asthma-usage-entries', '{existing_events}')")
    page.reload()

    entries = page.locator(".entry")
    expect(entries).to_have_count(1)
    expect(entries.first).to_contain_text("2026-01-30")
    expect(entries.first).to_contain_text("2 doses")


CORS_HEADERS = {
    "Access-Control-Allow-Origin": "*",
    "Access-Control-Allow-Headers": "authorization",
}


def _stub_backend_status(
    page: Page, status: int, body: dict | None = None
) -> list[str]:
    """Stub /code and /status; return the Authorization headers seen on /status."""
    status_auth_headers: list[str] = []

    def respond_code(route):
        route.fulfill(status=200, json={"code": "ABC123"}, headers=CORS_HEADERS)

    def respond_status(route):
        if route.request.method == "OPTIONS":
            route.fulfill(status=200, headers=CORS_HEADERS)
            return
        status_auth_headers.append(route.request.headers.get("authorization", ""))
        if status == 0:
            route.abort()
            return
        route.fulfill(status=status, json=body or {}, headers=CORS_HEADERS)

    page.route("**/code", respond_code)
    page.route("**/status", respond_status)
    return status_auth_headers


def _load_signed_in(page: Page, frontend_url: str) -> None:
    page.goto(frontend_url)
    page.evaluate("localStorage.setItem('asthma-auth-token', 'saved-token')")
    page.reload()


NO_BACKUP = {
    "ok": False,
    "problems": [{"code": "backup_missing", "message": "No database backups found"}],
}


def test_backend_warning_shows_problem_when_signed_in(page: Page, frontend_url: str):
    seen = _stub_backend_status(page, 200, NO_BACKUP)
    _load_signed_in(page, frontend_url)

    summary = page.locator("#backend-warning-summary")
    expect(summary).to_be_visible()
    expect(summary).to_have_attribute(
        "aria-label", "Server problem: No database backups found"
    )
    summary.click()
    expect(page.locator("#backend-warning-list")).to_contain_text(
        "No database backups found"
    )
    assert seen[0] == "Bearer saved-token"


def test_backend_warning_lists_every_problem(page: Page, frontend_url: str):
    _stub_backend_status(
        page,
        200,
        {
            "ok": False,
            "problems": [
                {
                    "code": "backup_stale",
                    "message": "No database backup since 2026-12-05",
                },
                {"code": "other", "message": "Something else"},
            ],
        },
    )
    _load_signed_in(page, frontend_url)

    expect(page.locator("#backend-warning-summary")).to_have_attribute(
        "aria-label", "2 server problems"
    )
    page.locator("#backend-warning-summary").click()
    expect(page.locator("#backend-warning-list li")).to_have_text(
        ["No database backup since 2026-12-05", "Something else"]
    )


@pytest.mark.parametrize(
    ("status", "body"),
    [
        (200, {"ok": True, "problems": []}),
        (401, {"error": "Invalid token"}),
        (503, {}),
        (0, None),
    ],
)
def test_backend_warning_hidden_when_nothing_is_wrong_or_status_unavailable(
    page: Page, frontend_url: str, status: int, body: dict | None
):
    _stub_backend_status(page, status, body)
    _load_signed_in(page, frontend_url)

    expect(page.locator("#sync-status-text")).not_to_have_text("Checking connection...")
    expect(page.locator("#backend-warning")).to_be_hidden()


def test_backend_warning_not_requested_or_shown_when_signed_out(
    page: Page, frontend_url: str
):
    seen = _stub_backend_status(page, 200, NO_BACKUP)
    page.goto(frontend_url)

    expect(page.locator("#backend-warning")).to_be_hidden()
    assert seen == []


def test_backend_warning_disappears_on_disconnect(page: Page, frontend_url: str):
    _stub_backend_status(page, 200, NO_BACKUP)
    _load_signed_in(page, frontend_url)
    expect(page.locator("#backend-warning-summary")).to_be_visible()

    open_sync_card(page)
    page.once("dialog", lambda dialog: dialog.accept())
    page.locator("#disconnect-sync").click()

    expect(page.locator("#backend-warning")).to_be_hidden()


def _open_work_tab_on(page: Page, frontend_url: str, today: date) -> None:
    """Open the work tab as if `today` were the current date.

    Chromium has Temporal, which ignores Playwright's clock, so both are pinned.
    """
    page.clock.set_fixed_time(
        datetime(today.year, today.month, today.day, 12, tzinfo=UTC)
    )
    page.add_init_script(
        "Temporal.Now.plainDateISO = () => Temporal.PlainDate.from("
        f"'{today.isoformat()}');"
    )
    page.goto(f"{frontend_url}?tab=work")


def test_work_tab_highlights_only_today_in_the_current_month(
    page: Page, frontend_url: str
):
    """Today's row is marked, also for assistive technology, and nothing is marked in other months."""
    _open_work_tab_on(page, frontend_url, date(2026, 3, 18))

    today = page.locator(".work-day.today")
    expect(today).to_have_count(1)
    expect(today).to_have_attribute("data-date", "2026-03-18")
    expect(today).to_have_attribute("aria-current", "date")

    page.locator("#work-prev-month").click()
    expect(page.locator("#work-month-label")).to_have_text("February 2026")
    expect(page.locator(".work-day.today")).to_have_count(0)

    page.locator("#work-next-month").click()
    page.locator("#work-next-month").click()
    expect(page.locator("#work-month-label")).to_have_text("April 2026")
    expect(page.locator(".work-day.today")).to_have_count(0)

    page.locator("#work-prev-month").click()
    expect(page.locator(".work-day.today")).to_have_attribute("data-date", "2026-03-18")


def test_work_tab_highlights_today_when_it_is_a_weekend(page: Page, frontend_url: str):
    _open_work_tab_on(page, frontend_url, date(2026, 3, 14))

    today = page.locator(".work-day.today")
    expect(today).to_have_count(1)
    expect(today).to_have_attribute("data-date", "2026-03-14")
    expect(today).to_have_class("work-day weekend today")


PENDING_DELETE_KEYS = (
    "asthma-pending-deletes",
    "ritalin-pending-deletes",
    "work-pending-deletes",
)


def sign_in_with_backend(page: Page, backend_url, code: str) -> tuple[str, str]:
    """Point the app at the test backend, signed in as a fresh account. Returns (base_url, token)."""
    base_url, db_file = backend_url
    token = seed_signed_in_account(db_file, code)
    page.add_init_script(
        f"window.backendUrl = '{base_url}'; localStorage.setItem('asthma-auth-token', '{token}');"
    )
    return base_url, token


def cloud_asthma_event_ids(base_url: str, token: str) -> list[str]:
    import requests

    response = requests.get(
        f"{base_url}/events", headers={"Authorization": f"Bearer {token}"}, timeout=5
    )
    return [event["id"] for event in response.json()["events"]]


def wait_for_cloud_asthma_event_count(
    page: Page, base_url: str, token: str, count: int
) -> None:
    for _ in range(40):
        if len(cloud_asthma_event_ids(base_url, token)) == count:
            return
        page.wait_for_timeout(250)
    raise AssertionError(
        f"cloud never reached {count} asthma events: {cloud_asthma_event_ids(base_url, token)}"
    )


def log_one_ventoline_dose(page: Page) -> None:
    page.locator("#increment").click()
    page.locator("#save").click()
    expect(page.locator(".entry")).to_have_count(1)


def test_automatic_push_with_no_changes_is_silent(
    page: Page, frontend_url: str, backend_url
):
    sign_in_with_backend(page, backend_url, "AUTOIDLE")
    page.goto(frontend_url)
    with page.expect_response("**/status"):
        page.evaluate("window.dispatchEvent(new Event('online'))")
    expect(page.locator("#toast")).to_be_empty()


def test_new_entry_uploads_without_pressing_sync(
    page: Page, frontend_url: str, backend_url
):
    base_url, token = sign_in_with_backend(page, backend_url, "AUTOPUSH")
    page.goto(frontend_url)

    log_one_ventoline_dose(page)

    wait_for_cloud_asthma_event_count(page, base_url, token, 1)
    expect(page.locator("#toast.show")).to_have_text("✓ Synced to cloud")


def test_failed_cloud_delete_is_retried_and_not_resurrected(
    page: Page, frontend_url: str, backend_url
):
    base_url, token = sign_in_with_backend(page, backend_url, "AUTODEL")
    page.goto(frontend_url)
    log_one_ventoline_dose(page)
    wait_for_cloud_asthma_event_count(page, base_url, token, 1)

    def fail_deletes(route):
        if route.request.method == "DELETE":
            route.fulfill(status=500, body="{}")
        else:
            route.continue_()

    page.route("**/events", fail_deletes)
    with page.expect_response("**/status"):
        page.locator(".entry").first.locator("button.ghost").click()
    expect(page.locator("#entries")).to_contain_text("No history yet")
    expect(page.locator("#toast")).to_have_text("Entry removed")

    open_sync_card(page)
    page.locator("#sync-from-cloud").click()
    page.wait_for_timeout(1000)
    expect(page.locator("#entries")).to_contain_text("No history yet")
    assert len(cloud_asthma_event_ids(base_url, token)) == 1

    page.reload()
    assert page.evaluate("localStorage.getItem('asthma-pending-deletes')") is not None

    page.unroute("**/events")
    page.evaluate("window.dispatchEvent(new Event('online'))")
    wait_for_cloud_asthma_event_count(page, base_url, token, 0)
    expect(page.locator("#toast.show")).to_have_text("✓ Synced to cloud")


def test_reconnecting_keeps_pending_deletes(page: Page, frontend_url: str, backend_url):
    """A delete that never reached the cloud must survive disconnecting and signing in again."""
    sign_in_with_backend(page, backend_url, "AUTODISC")
    page.goto(frontend_url)
    for key in PENDING_DELETE_KEYS:
        page.evaluate(f"localStorage.setItem('{key}', '[\"x\"]')")

    open_sync_card(page)
    page.once("dialog", lambda dialog: dialog.accept())
    page.locator("#disconnect-sync").click()

    for key in PENDING_DELETE_KEYS:
        assert page.evaluate(f"localStorage.getItem('{key}')") == '["x"]'


def test_automatic_push_shows_session_expired(
    page: Page, frontend_url: str, backend_url
):
    sign_in_with_backend(page, backend_url, "AUTO401")
    page.route(
        "**/events/batch",
        lambda route: route.fulfill(status=401, body='{"error": "unauthorized"}'),
    )
    page.goto(frontend_url)

    log_one_ventoline_dose(page)

    expect(page.locator("#sync-status-text")).to_contain_text("Session expired")
    expect(page.locator("#toast")).to_have_text("Saved")


def sign_in_second_device(page: Page, backend_url, token: str) -> Page:
    """A second browser context signed in to the same account with the same token."""
    base_url, _ = backend_url
    browser = page.context.browser
    assert browser is not None
    other = browser.new_context().new_page()
    other.add_init_script(
        f"window.backendUrl = '{base_url}'; localStorage.setItem('asthma-auth-token', '{token}');"
    )
    return other


def test_delete_on_one_device_removes_the_event_on_another_after_sync(
    page: Page, frontend_url: str, backend_url
):
    base_url, token = sign_in_with_backend(page, backend_url, "TOMBTWO")
    page.goto(frontend_url)
    log_one_ventoline_dose(page)
    wait_for_cloud_asthma_event_count(page, base_url, token, 1)

    other = sign_in_second_device(page, backend_url, token)
    other.goto(frontend_url)
    open_sync_card(other)
    other.locator("#sync-from-cloud").click()
    expect(other.locator(".entry")).to_have_count(1)

    page.locator(".entry").first.locator("button.ghost").click()
    wait_for_cloud_asthma_event_count(page, base_url, token, 0)

    other.locator("#sync-from-cloud").click()
    expect(other.locator("#entries")).to_contain_text("No history yet")
    other.context.close()


def test_empty_cloud_response_does_not_wipe_local_events(
    page: Page, frontend_url: str, backend_url
):
    base_url, token = sign_in_with_backend(page, backend_url, "TOMBWIPE")
    page.goto(frontend_url)
    log_one_ventoline_dose(page)
    wait_for_cloud_asthma_event_count(page, base_url, token, 1)

    page.route(
        "**/events",
        lambda route: (
            route.fulfill(
                status=200,
                content_type="application/json",
                headers={"Access-Control-Allow-Origin": "*"},
                body='{"events": [], "deleted": []}',
            )
            if route.request.method == "GET"
            else route.continue_()
        ),
    )
    open_sync_card(page)
    page.locator("#sync-from-cloud").click()
    expect(page.locator("#toast")).to_contain_text("Already in sync")

    expect(page.locator(".entry")).to_have_count(1)


def test_another_device_receives_a_new_entry_on_open_without_pressing_sync(
    page: Page, frontend_url: str, backend_url
):
    base_url, token = sign_in_with_backend(page, backend_url, "AUTOPULL")
    page.goto(frontend_url)
    log_one_ventoline_dose(page)
    wait_for_cloud_asthma_event_count(page, base_url, token, 1)

    other = sign_in_second_device(page, backend_url, token)
    other.goto(frontend_url)

    expect(other.locator(".entry")).to_have_count(1)
    other.context.close()
