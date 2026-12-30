# Asthma Tracker Backend

Flask API for tracking asthma medication usage with token authentication and rate limiting.

## Features

- ✅ Token-based authentication
- ✅ Rate limiting per IP address
- ✅ CORS configuration
- ✅ Environment-based configuration
- ✅ Production-ready with ProxyFix for nginx
- ✅ Docker support
- ✅ 90 tests with 96.60% coverage

## Deployment

**Production deployment with Docker (Recommended):**

See [docs/DEPLOY.md](../docs/DEPLOY.md) for complete guide using GitHub Container Registry.

```bash
# Pull latest image from GitHub
docker compose -f docker-compose.prod.yml pull

# Start container
docker compose -f docker-compose.prod.yml up -d
```

Images are automatically built and published to `ghcr.io/fredrikmeyer/codex/backend` on every push to main.

## Administer six-character code sign-in

Code sign-in is controlled per account through the SQLite database, not the app UI. Run the command on the server after deploying a backend image that includes `app.code_signin_admin`. From the directory containing the production compose file:

```bash
# Disable sign-in using the six-character code for one account
docker compose -f docker-compose.prod.yml exec asthma-backend python -m app.code_signin_admin disable --db /app/data/codex.db

# Restore code sign-in for that account
docker compose -f docker-compose.prod.yml exec asthma-backend python -m app.code_signin_admin enable --db /app/data/codex.db
```

Both commands prompt for the account's six-character code without echoing it; don't put the code in the command line or logs. Use an interactive terminal for the prompt. The `--db` path is inside the container and must point to the existing active database; production compose mounts it at `/app/data/codex.db`.

Disabling requires that the account has a passkey and an active recovery-code set from which a code has been successfully redeemed since recovery-test tracking was added, with at least one code remaining. A test made before tracking was added is not recorded; testing another code consumes it. If the prerequisites aren't met, the command leaves the setting unchanged. Re-enabling lets anyone who knows the six-character code sign in again.

The setting changes only the selected account. Existing sessions remain valid, and the code remains an internal account identifier. Do not roll back to an application version that ignores this setting or session revocations: it could re-enable code access or accept revoked tokens. See [the passkey management plan](../docs/archive/passkey-management-recovery-plan.md) for the rollout context.

## Project Structure

```
backend/
├── app/          # Application code
│   ├── __init__.py
│   └── main.py
└── tests/        # Test code
    ├── __init__.py
    └── test_login_flow.py
```

## Usage

- `uv run python -m app.main` - to run your Flask app
- `uv add <package>` - to add new dependencies
- `uv sync` - to sync dependencies from the lockfile

## API Endpoints

### Authentication
- **POST `/generate-code`** - Generate a new 4-character authentication code
  - Response: `{"code": "AB12"}`

- **POST `/login`** - Validate an authentication code
  - Request: `{"code": "AB12"}`
  - Response: `{"status": "ok"}`

- **POST `/generate-token`** - Exchange a code for a long-lived API token
  - Request: `{"code": "AB12"}`
  - Response: `{"token": "64-char-hex-string"}`
  - With SQLite enabled, each request issues a new token; earlier tokens remain valid. JSON-only mode returns the existing token.

### Data
- **POST `/logs`** - Store an asthma log entry (supports dual authentication)
  - **Option 1 - Code auth** (backward compatible):
    - Request: `{"code": "AB12", "log": {"date": "2026-02-09", "spray": 2, "ventoline": 1}}`
    - Response: `{"status": "saved"}`
  - **Option 2 - Token auth** (recommended):
    - Headers: `Authorization: Bearer <64-char-token>`
    - Request: `{"log": {"date": "2026-02-09", "spray": 2, "ventoline": 1}}`
    - Response: `{"status": "saved"}`
  - Note: Token auth is preferred; code in body is not required when using token

## Running Tests

### Quick Start

Use the test script from project root:
```bash
# Run all tests with coverage + type checking (recommended)
./test.sh

# Fast mode (no coverage, no type checking)
./test.sh --fast

# Type checking only
./test.sh --typecheck

# Only E2E tests
./test.sh --e2e

# Only unit tests
./test.sh --unit

# Watch mode (auto-rerun on changes)
./test.sh --watch

# Specific test file
./test.sh tests/test_login_flow.py

# Show help
./test.sh --help
```

Or from the backend directory:
```bash
cd backend
./run_tests.sh
```

### Manual pytest commands

```bash
# All tests with coverage
uv run pytest --cov=app --cov-report=term-missing

# Verbose output
uv run pytest -v

# Specific test file
uv run pytest tests/test_login_flow.py

# E2E tests only
uv run pytest tests/test_e2e.py
```

### Type Checking

The project uses [ty](https://github.com/astral-sh/ty), an extremely fast Python type checker from Astral.

```bash
# Type check the codebase
uv run ty check app tests

# Type checking is automatically run with ./test.sh
./test.sh

# Run only type checking
./test.sh --typecheck
```

Type checking is also enforced in CI - all pull requests must pass type checking.

## Optional Web Push

Push is off without both environment variables. Generate a P-256 private key
once on a trusted machine in the backend directory. Keep the output secret.

```sh
uv run python -c 'from cryptography.hazmat.primitives.asymmetric import ec; from webauthn.helpers import bytes_to_base64url; print(bytes_to_base64url(ec.generate_private_key(ec.SECP256R1()).private_numbers().private_value.to_bytes(32)))'
```

Set `VAPID_PRIVATE_KEY` to the output and `VAPID_SUBJECT` to a contact URI
such as `mailto:admin@example.org` in the server's private Compose `.env`.
Recreate the container after changing the environment. Keep the key stable
across deploys. After rotation, disable and re-enable on each device.

The authenticated `GET /push/config` exposes only the public key. Under
`/push/devices/<uuid>`, POST saves the browser subscription, GET checks
the registration, DELETE disables it and POST to the `/test` suffix sends
one encrypted test. Use a separate random UUID per installation. Devices
belong to the signed-in session and are removed on revocation. Sign in again
with a passkey if the current token predates hashed sessions. Protect database
snapshots like the live database, since both contain push subscriptions.

### Scheduling reminders

After configuring VAPID, install one timer on the Docker host. For example,
add this line to the crontab of the user that runs the deployment.

```cron
*/5 * * * * docker exec asthma-backend flask --app app.main send-reminders
```

The same command runs one check immediately. It can send real reminders to
opted-in devices. Remove the timer to stop scheduled sends without affecting
logging, backups or sync. The command reports provider acceptances and failures,
not delivery receipts. A five-minute interval leaves room for brief downtime
inside the 15-minute delivery window. SQLite claims each reminder before the
request, so a timeout or crash may skip an alert but repeating the command
will not send it again that day.

Preferences use an IANA time zone and local 24-hour times. A pause ends on
the selected date. The first occurrence of a repeated clock time wins and
a skipped time rolls forward by the daylight-saving gap. All schedules are
off by default. Work checks skip Norwegian holidays and days off. A month-end
review takes precedence over the daily or Friday check. Log reminders use
only synced records and can arrive after an offline edit. A backup warning
is sent once per outage until the next healthy check.
