# Local Development Guide

## Quick Start

Start both backend and frontend servers with a single command:

```bash
./dev.sh
```

This will start:
- **Backend (Flask)**: http://localhost:5001
- **Frontend (Static Server)**: http://localhost:8000

**Note**: We use port 5001 for the backend because macOS uses port 5000 for AirPlay Receiver.

Press `Ctrl+C` to stop both services.

## What the dev script does

1. Starts Flask backend on port 5001 with debug mode
2. Starts Python HTTP server for frontend on port 8000
3. Waits for backend to be ready (health check)
4. Shows you both URLs
5. Logs output to `/tmp/codex-backend.log` and `/tmp/codex-frontend.log`
6. Cleanly shuts down both services when you press Ctrl+C

## Viewing logs

While the servers are running, you can view logs in separate terminals:

```bash
# Backend logs
tail -f /tmp/codex-backend.log

# Frontend logs
tail -f /tmp/codex-frontend.log
```

## Manual setup (if you prefer)

### Backend only

```bash
cd backend
uv sync                              # Install dependencies
export ALLOWED_ORIGINS="http://localhost:8000"  # Enable CORS for local frontend
uv run flask --app app.main run --debug --port 5001
```

### Frontend only

```bash
cd frontend
python3 -m http.server 8000
```

Then open http://localhost:8000 in your browser.

## Testing

Run the complete suite before every commit:

```bash
./test.sh
```

It runs, in order: `tsc` over the frontend, the Deno unit tests, `ruff`, `ty`, and the backend
`pytest` suite with coverage (which includes the Playwright frontend tests). Do not use
`--fast` as the last check before a commit; it skips `ty`, which CI always runs.

| Command | What it runs |
|---------|--------------|
| `./test.sh` | Everything, with coverage and type checking |
| `./test.sh --ci` | What CI runs: everything, plus XML coverage for Codecov |
| `./test.sh --fast` | Tests without coverage, for quick iteration only |
| `./test.sh --typecheck` | Only `ty` |
| `./test.sh --unit` | Backend tests except the E2E files |
| `./test.sh --e2e` | Only the backend HTTP E2E tests |
| `./test.sh --frontend` | Only the Playwright frontend tests |
| `./test.sh tests/test_app.py` | One file |

`tsc` and the Deno unit tests run first in every mode; the options only change the backend part.

### One-time setup

```bash
cd backend && uv sync && uv run playwright install chromium   # Python deps and the browser
cd ../frontend && npm ci                                       # TypeScript, for tsc
```

Deno must be installed too. It runs the frontend unit tests because it ships the Temporal API.

### Kinds of tests

- **Backend unit and integration** (`backend/tests/test_*.py`): the Flask test client against
  SQLite, usually `create_app(":memory:")` or a file in `tmp_path`. Fast, no network.
- **Backend HTTP E2E** (`test_e2e.py`): a real server on a background thread (port 5556),
  driven with `requests`.
- **Frontend E2E** (`test_frontend_e2e.py`): Chromium via Playwright against the real
  `frontend/` files. The test starts its own static server and its own backend on free ports.
  Accounts are seeded straight into SQLite.
- **Frontend unit tests** (`frontend/test/*.test.js`): `node:test` files run by Deno,
  `deno test --allow-read frontend/test/*.test.js`.

### Running a subset

From `backend/`:

```bash
uv run pytest tests/test_events.py                  # one file
uv run pytest tests/test_events.py::test_name -x    # one test, stop at the first failure
uv run pytest -k "ritalin and batch"                # by name
uv run pytest --lf                                  # only what failed last time
uv run pytest tests/test_frontend_e2e.py --headed   # watch the browser
```

### Adding a test

```python
# backend/tests/test_my_feature.py
import pytest
from app.main import create_app

@pytest.fixture()
def client():
    app = create_app(":memory:")
    app.config["TESTING"] = True
    with app.test_client() as client:
        yield client

def test_my_endpoint_rejects_missing_token(client):
    assert client.post("/my-endpoint", json={}).status_code == 401
```

Name tests after the behaviour (`test_rejects_expired_token`), use `pytest.mark.parametrize` for
table-style cases, and commit tests in the same commit as the code they cover.

### Screenshots of app states

```bash
./screenshots.sh --list                      # the states
./screenshots.sh                             # all states, desktop and mobile
./screenshots.sh --only work sync --viewport mobile --today 2026-03-18
```

Writes PNGs to `backend/test_screenshots/` (git-ignored). It serves the real frontend, starts a
real backend on a temporary database for the signed-in states, seeds browser storage and pins
the date, so the images are reproducible. Each state waits for an element that proves it was
reached, and the run fails if one is not. Add a state by adding a `Scenario` in
`backend/tools/screenshot_states.py`.

### CI

`.github/workflows/ci.yml` runs `./test.sh --ci` on pushes and pull requests to `main` that
touch `backend/` or `frontend/`, with the Python version from `mise.toml`, Deno 2 and Node 22.
Coverage goes to Codecov. CI only runs on pull requests that target `main`.

### Troubleshooting

- **Playwright reports a missing browser:** run `uv run playwright install chromium`.
- **A page loads but ignores clicks:** a JavaScript module probably failed to load, so `app.js`
  never ran. Log `page.on("requestfailed")` and console errors. This is how a flaky test server
  that dropped parallel module requests was found.
- **Tests pass locally but fail in CI:** run `uv sync` and `./test.sh --ci`, and check the
  Python version matches `mise.toml`.

## Configuration

### Backend

The frontend automatically detects localhost and uses `http://localhost:5001` as the backend URL.

The backend URL is configured in `frontend/config.js`:
```javascript
export const backendUrl = window.backendUrl || (window.location.hostname === 'localhost'
  ? 'http://localhost:5001'
  : 'https://asthma.fredrikmeyer.net');
```

### Environment Variables

Backend supports these environment variables (all optional for development):

- `ALLOWED_ORIGINS` - CORS allowed origins (default: `*` in dev mode)
- `DB_FILE` - Path to the SQLite database (default: `backend/data/codex.db`)
- `PRODUCTION` - Enable production mode (default: `false`)

Create `backend/.env` file for custom configuration:
```bash
ALLOWED_ORIGINS=http://localhost:8000
DB_FILE=/tmp/codex.db
```

## Troubleshooting

### Port already in use

If you get "Address already in use" errors:

```bash
# Find process using port 5001 (backend)
lsof -i :5001

# Find process using port 8000 (frontend)
lsof -i :8000

# Kill specific process
kill -9 <PID>

# Or kill all Flask processes
pkill -f "flask --app app.main"

# Or kill all Python HTTP servers
pkill -f "python3 -m http.server"
```

**Note**: macOS uses port 5000 for AirPlay Receiver. If you see "AirTunes" errors, make sure you're using port 5001 for the backend.

### Frontend can't reach backend

1. Check backend is running: `curl http://localhost:5001/health`
2. Check browser console for CORS errors
3. Verify `backendUrl` in frontend/app.js
4. Check CORS configuration:
   ```bash
   # Test CORS headers
   curl -i -H "Origin: http://localhost:8000" http://localhost:5001/health | grep Access-Control

   # Should show:
   # Access-Control-Allow-Origin: http://localhost:8000
   # Access-Control-Allow-Credentials: true
   ```
5. Ensure `ALLOWED_ORIGINS` is set correctly (dev.sh does this automatically)

### uv not found

Install uv (Python package manager):
```bash
curl -LsSf https://astral.sh/uv/install.sh | sh
```

## Development Workflow

Typical development cycle:

1. Start servers: `./dev.sh`
2. Make changes to code
3. Frontend: Reload browser (changes are immediate)
4. Backend: Flask auto-reloads on file changes
5. Run tests: `./test.sh`
6. Commit changes

## Hot Reload

- **Frontend**: Changes to HTML/CSS/JS are immediate - just refresh browser
- **Backend**: Flask debug mode auto-reloads on Python file changes

## API Documentation

See [backend/README.md](../backend/README.md#api-endpoints) for API endpoint documentation.

Test endpoints with curl:

```bash
# Generate code
curl -X POST http://localhost:5001/generate-code

# Health check
curl http://localhost:5001/health

# Save log (requires authentication)
curl -X POST http://localhost:5001/logs \
  -H "Content-Type: application/json" \
  -H "Authorization: Bearer YOUR_TOKEN" \
  -d '{"log": {"date": "2026-02-12", "spray": 2, "ventoline": 1}}'

# Get logs (requires authentication)
curl http://localhost:5001/logs \
  -H "Authorization: Bearer YOUR_TOKEN"
```
