# SQLite Migration Plan

## Goal

Replace the current JSON file storage (`storage.json`) with SQLite, while:
- Keeping all existing behaviour identical
- Adding a nightly JSON backup of the database
- Keeping `fetch-app-logs.sh` working (unaffected — it reads Docker stdout logs, not data files)

---

## Current Architecture (migration complete)

```
main.py  ──► CodeRepository  ──► sqlite_storage.py  ──► codex.db
              (codes management)

main.py  ──► LogRepository   ──► sqlite_storage.py  ──► codex.db
              (events, ritalin_events)
```

Repositories read from and write to SQLite only; all JSON code is gone. The database path is
the `create_app()` argument, then `DB_FILE`, then `backend/data/codex.db`. The old
`storage.json` stays on the host as a static archive and is never read or written.

---

## Target Architecture

```
main.py  ──► CodeRepository  ──► sqlite_storage.py  ──► codex.db
repository.py (LogRepository)  ──► sqlite_storage.py  ──► codex.db

backup_scheduler.py (in-app thread)  ──► codex.db  ──► backups/codex-YYYY-MM-DD.db
```

SQLite chosen over PostgreSQL because:
- Zero ops overhead (single file, no server process)
- Built into Python's standard library (`sqlite3`)
- Sufficient for the load (one household, occasional syncs)
- Simple backup: copy the file or dump to JSON

---

## Database Schema

```sql
CREATE TABLE codes (
    code               TEXT PRIMARY KEY,
    created_at         TEXT NOT NULL,
    last_login_at      TEXT,
    token              TEXT,
    token_generated_at TEXT
);

CREATE TABLE asthma_events (
    id          TEXT PRIMARY KEY,
    code        TEXT NOT NULL,
    date        TEXT NOT NULL,
    timestamp   TEXT NOT NULL,
    type        TEXT NOT NULL,
    count       INTEGER NOT NULL,
    preventive  INTEGER NOT NULL DEFAULT 0,   -- SQLite has no BOOLEAN
    received_at TEXT NOT NULL
);

CREATE TABLE ritalin_events (
    id          TEXT PRIMARY KEY,
    code        TEXT NOT NULL,
    date        TEXT NOT NULL,
    timestamp   TEXT NOT NULL,
    count       INTEGER NOT NULL,
    received_at TEXT NOT NULL
);
```

No foreign key constraints — keeps migration and tooling simple.

---

## Backward Compatibility Principle

**Write to both JSON and SQLite until the very last step.** At every intermediate step the
JSON file remains a consistent, up-to-date copy of all data. Rolling back to JSON-only is
always possible by reverting a single commit.

---

## Incremental Steps (Expand → Migrate → Contract)

Every step must leave all tests passing before proceeding to the next.

### Step 1 — Add `sqlite_storage.py` alongside `storage.py` ✅ DONE

`SqliteStorage` class with `get_codes`, `upsert_code`, `insert_event`, `get_events`,
`insert_ritalin_event`, `get_ritalin_events`. Fully tested. JSON storage untouched.

### Step 2 — Add `CodeRepository` to `repository.py` ✅ DONE

`CodeRepository` extracted from `main.py`, backed by JSON. `main.py` updated to use it.
Tests written and passing.

### Step 3 — Expand `SqliteStorage` with missing code-query methods ✅ DONE

`CodeRepository` needs two read operations that `SqliteStorage` does not yet have:
- `get_code_for_token(token: str) -> str | None`
- `validate_token(token: str) -> bool`

Add these to `SqliteStorage` with tests. No callers change yet. ✅ Tests pass.

### Step 4 — Dual-write: repositories write to JSON *and* SQLite ✅ DONE

Change `CodeRepository` and `LogRepository` constructors to accept both a `Path` (JSON)
and a `SqliteStorage` instance. Every mutation writes to **both** backends. Reads continue
to come from JSON (no behaviour change, easy rollback).

`create_app()` creates one `SqliteStorage(DB_FILE)` and passes it alongside the existing
`DATA_FILE` path to both repositories. Both `docker-compose.yml` and `docker-compose.prod.yml`
set `DB_FILE=/app/data/codex.db` so dual-write is active in production from this step.

All existing tests pass unchanged (they use JSON fixtures). Integration tests confirm
SQLite receives the same data on each write. ✅ Tests pass.

### Step 5 — One-time startup migration: JSON → SQLite ✅ DONE

Add `migrate_json_to_sqlite(json_path: Path, storage: SqliteStorage) -> None` in
`backend/app/migrate.py`:

1. If `json_path` does not exist → skip (fresh install).
2. Load JSON.
3. Insert all `codes` via `upsert_code` (idempotent).
4. Insert all `events` via `insert_event` with `INSERT OR IGNORE`.
5. Insert all `ritalin_events` via `insert_ritalin_event` with `INSERT OR IGNORE`.
6. Write sentinel file `json_path.with_suffix('.migrated')` so it never runs twice.

Call from `create_app()` before serving requests. After this step SQLite is fully populated
with all historical data *and* receives every new write via Step 4's dual-write.

Write tests covering migrated data is readable through repositories. ✅ Tests pass.

### Step 6 — Switch reads to SQLite ✅ DONE

Change `CodeRepository` and `LogRepository` to read from `SqliteStorage` instead of JSON.
Writes still go to both (dual-write continues — JSON remains a live backup).

This is the first step where SQLite becomes the source of truth for reads. Rollback is still
one commit away: swap reads back to JSON.

Update test fixtures to use `SqliteStorage(':memory:')` as the primary. ✅ Tests pass.

### Step 7 — Replace the JSON backup with daily SQLite snapshots

Decision (2026-12-07): the JSON dual-write is not a complete backup (it lacks passkeys,
sessions, recovery codes and revoked tokens), so it is replaced by a snapshot of the whole
database taken inside the app.

- ✅ `backend/app/backup.py`: `backup_if_due()` copies `codex.db` with `sqlite3.backup()` to
  `codex-YYYY-MM-DD.db` and keeps the newest `BACKUP_KEEP` (default 30). An exclusive
  non-blocking `flock` on `.backup.lock` means only one gunicorn worker copies; the OS
  releases it if that worker dies.
- ✅ `backend/app/backup_scheduler.py`: a daemon thread that runs `backup_if_due` on start-up
  and then hourly, so a restart that missed the usual time still catches up. Started from
  `create_app()` only when `BACKUP_DIR` is set; both compose files set
  `BACKUP_DIR=/app/data/backups`.
- Deploy, then confirm a `codex-YYYY-MM-DD.db` file appears in `data/backups/`. This is the
  gate for Step 9. Restore by copying a snapshot over `codex.db` while the app is stopped.
- `fetch-db.sh` already downloads a consistent snapshot to a local machine.

### Step 8 — Show a warning in the frontend when the backend is unhealthy ✅ DONE

A small warning triangle appears in the frontend when something is wrong on the server, the
first case being "no recent backup". It is hidden when everything is fine.

- **Backend.** A framework-independent `backup_status(directory, now)` in `backup.py` returns
  the problems found, for example `{"code": "backup_missing", "message": "No backup in the
  last 36 hours"}`. It derives the answer from the newest snapshot file on disk, not from
  in-process state, because the two gunicorn workers would otherwise disagree. A thin
  authenticated `GET /status` returns `{"ok": bool, "problems": [...]}`. `/health` is left
  alone: Docker's healthcheck uses it and it must stay a plain 200.
- **Frontend.** `api.js` fetches `/status` on start-up and after each sync when signed in. A
  pure function in a new module maps the response to what is shown, so it can be unit-tested.
  `ui.js` renders a triangle with an accessible label and a tooltip or popover listing the
  problems. A failed request or being offline shows nothing here, because sync errors are
  already reported elsewhere.
- **Checks.** Bump `CACHE` in `service-worker.js`. Take Playwright screenshots of every state:
  ok (no triangle), problem (triangle and message), signed out, and mobile and desktop.
- **Later.** Other problems can reuse the same channel, such as a failing scheduler or a
  database that cannot be written.

`/status` requires a token (decided 2026-12-07): only signed-in users have cloud data at risk, and
it avoids exposing server state. In production it also reports `backup_not_configured` when
`BACKUP_DIR` is unset. The triangle is a `<details>` in the header, so the popover needs no JS.
The title shrinks to 1.5rem below 600px so the triangle does not wrap it or shift the layout.

### Step 9 — Contract: stop JSON writes, remove `storage.py` ✅ DONE

Done in separate PRs once Step 7 was verified in production (2026-12-10):
- ✅ Remove the `Path`/JSON arguments from `CodeRepository` and `LogRepository`
- ✅ Remove the one-time log-to-events migration
- ✅ Delete `cleanup_tokens.py` (the plaintext token cleanup ran on 2026-11-15)
- ✅ Delete `storage.py` and `migrate.py`, and both start-up migration calls. Checked in
  production first: the `storage.migrated` sentinel exists and no code has a plaintext token.
- ✅ Remove `DATA_FILE` and `ASTHMA_DATA_FILE`: `create_app(db_file)` takes only the database
  path, and the compose files, `.env` examples and deployment docs are updated

The JSON file on disk is kept as a static archive but is no longer written. Rollback after
this step loses writes made since the deploy, because they exist only in SQLite; restore from
a snapshot in `data/backups/` if needed. ✅ Tests pass.

---

## Daily Snapshots (replaces the nightly JSON backup)

| Setting | Default | Meaning |
|---------|---------|---------|
| `BACKUP_DIR` | unset (disabled) | Directory for `codex-YYYY-MM-DD.db` snapshots |
| `BACKUP_KEEP` | `30` | Number of newest snapshots to keep (a file count, not a calendar window) |

Snapshots are named after the UTC day and are about the size of `codex.db`. The backup
directory lives on the same volume as the database, so it protects against corruption and
accidental deletes but not against losing the droplet; use `fetch-db.sh` to keep an
off-server copy.

---

## What Does Not Change

| Component | Status |
|-----------|--------|
| `fetch-app-logs.sh` | **Unchanged** — reads `docker logs` (stdout), not data files |
| All REST API endpoints | Unchanged (same request/response shapes) |
| Frontend JS | Unchanged |
| Service worker | Unchanged |
| Test runner (`test.sh`) | Unchanged |
| CI workflow | Unchanged |
| Rate limiting | Unchanged (still in-memory) |

---

## File Changelist Summary

| Action | File | Status |
|--------|------|--------|
| Create | `backend/app/sqlite_storage.py` | ✅ Done |
| Create | `backend/tests/test_sqlite_storage.py` | ✅ Done |
| Create | `backend/tests/test_code_repository.py` | ✅ Done |
| Modify | `backend/app/repository.py` — add `CodeRepository` (JSON-backed) | ✅ Done |
| Modify | `backend/app/main.py` — use `CodeRepository` | ✅ Done |
| Modify | `backend/app/sqlite_storage.py` — add `get_code_for_token`, `validate_token` | ✅ Done |
| Modify | `backend/app/repository.py` — dual-write JSON + SQLite | ✅ Done (later removed in Step 9) |
| Modify | `backend/docker-compose.yml` and `docker-compose.prod.yml` — add `DB_FILE` | ✅ Done |
| Create | `backend/app/migrate.py` | ✅ Done (later removed in Step 9) |
| Create | `backend/tests/test_migrate.py` | ✅ Done (later removed in Step 9) |
| Modify | `backend/app/repository.py` — switch reads to SQLite | ✅ Done |
| Create | `backend/app/backup.py`, `backup_scheduler.py` and tests | ✅ Done (Step 7) |
| Modify | `backend/app/main.py`, compose files: start scheduler, `BACKUP_DIR` | ✅ Done (Step 7) |
| Create | `/status` endpoint, `backendStatus.js`, warning triangle | ✅ Done (Step 8) |
| Modify | `backend/app/repository.py` — SQLite only | ✅ Done (Step 9) |
| Delete | `backend/app/storage.py`, `migrate.py`, `cleanup_tokens.py` | ✅ Done (Step 9) |

---

## Risks and Mitigations

| Risk | Mitigation |
|------|------------|
| Data loss during migration | Migration is additive (`INSERT OR IGNORE`); original JSON is never deleted |
| SQLite file corruption | WAL mode enabled (`PRAGMA journal_mode=WAL`) for crash safety |
| Concurrent writes under gunicorn (2 workers) | `threading.Lock` in `SqliteStorage`; gunicorn `--workers 1` is safer and sufficient for this load |
| Backup script fails silently | Script exits non-zero on error; cron logs to `/var/log/codex-backup.log` |
| Old backups filling disk | Script retains only last 30 days |
