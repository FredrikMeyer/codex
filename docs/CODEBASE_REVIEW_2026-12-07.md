# Codebase Review – 2026-12-07

A read-through of structure, `main.py`, `repository.py`, the SQLite migration plan, `IDEAS.md` and the UI review. The tests and the app were not run, so these are observations and not a verified audit.

## Cleanup

1. **Routes and repository methods are written three times.**
   - `create_app()` is about 900 lines. `/events`, `/ritalin-events` and `/work-events` each have `POST`, `POST batch`, `GET` and `DELETE`, and they are near-copies.
   - `LogRepository` repeats `save_*_batch`, `save_*`, `get_*` and `delete_*` per event type.
   - A fourth event type means touching about 8 places.
   - Proposal: a generic event-kind registry (pydantic model, table, route factory). Make it a structural-only commit, and do it after the dual-write is removed.

2. **The SQLite migration is stuck at Step 7.**
   - Dual-write to `storage.json` is still on. It carries `storage.py`, `migrate.py` and `migrate_logs_to_events`.
   - Each JSON write loads and rewrites the whole file, and the JSON write is not atomic with the SQLite write.
   - The JSON copy is already an incomplete backup: it holds codes, asthma, Ritalin and work events, but not passkeys, sessions, recovery codes or revoked tokens.
   - Decision (2026-12-07): drop dual-write and replace it with a daily SQLite backup. See `SQLITE_MIGRATION_PLAN.md`.

3. **Repo hygiene.**
   - `backend/coverage.xml` is tracked and not ignored.
   - `codex.db*` and `storage.json` at the repo root are untracked. The `codex-*.db` pattern doesn't match `codex.db`.
   - `pytest`, `pytest-playwright` and `requests` are runtime dependencies and belong in the `dev` group. They bloat the Docker image.
   - `docs/DEPLOY.md` and `docs/DEPLOYMENT_DOCKER.md` still describe backing up `storage.json`.

4. **Docs sprawl.** `docs/` has about 20 files.
   - Finished plans: `IMPLEMENTATION_PLAN`, `passkey-plan`, `EVENT_LOG_PLAN`, `auth-token-rollout`.
   - Overlapping deployment docs: `DEPLOY`, `DEPLOYMENT`, `DEPLOYMENT_DOCKER`, `AUTOMATED_DEPLOYMENT_SETUP`.
   - Overlapping testing docs: `TESTING_SETUP`, `TEST_COMMANDS`, `FRONTEND_TESTS`.
   - Merge them, and move finished plans to `docs/archive/`.

5. **Config defaults.**
   - `WEBAUTHN_RP_ID` and `WEBAUTHN_ORIGIN` default to `fredrikmeyer.net`.
   - `ALLOWED_ORIGINS` defaults to `*` while `supports_credentials=True`.
   - `DATA_FILE` has a legacy second env name, `ASTHMA_DATA_FILE`.
   - Fail loudly when `PRODUCTION` is true and these are unset.

6. **Frontend.**
   - `syncService.js` is 677 lines and mixes DOM, passkeys, sessions, sync and recovery. That breaks the "syncService does I/O" split.
   - `app.js` has parallel `renderAll`, `renderRitalinAll` and `renderWork`.
   - Split `syncService.js` into auth UI, passkeys UI and sync actions.

## Bad patterns

- The service-worker `CACHE` is bumped by hand (at `v47`). Derive it from a content hash or version stamp.
- Sync is manual and has no visible conflict story. Check whether a delete can be resurrected by another device syncing down. Tombstones or `deleted_at` would fix it.
- `/test-protected` is a production route. Remove it or gate it behind a debug flag.
- `backend/tests/test_frontend_e2e.py` is 1300 lines. Split it by tab and share fixtures.
- Check that each events table has an index on `(code, date)`.

## Open work already written down

- `UI_REVIEW_2026-12-06.md`. The top three items are the biggest usability wins: collapse the sync card, demote the alternative sign-in buttons, and densify the work tab.
- `IDEAS.md`, best value for effort:
  - quick-log button
  - undo-delete toast
  - weekly rescue-dose threshold chart (GINA: more than 2 per week)
  - JSON backup and restore
  - sync status indicator
  - dark/light theme fix (`color-scheme: light dark` with only a dark palette)

## New ideas

- Work hours: overtime carry-over across months, Norwegian holiday calendar integration, CSV export for timesheets.
- Ritalin reminder (web push or `.ics` feed).
- Time-limited read-only share link for the doctor.
- Structured logs and a failed-sync counter, so `fetch-app-logs.sh` is needed less.

## Suggested order

1. Housekeeping: ignores, dev dependencies, untracked scripts.
2. Replace dual-write with a daily SQLite backup (SQLite migration Steps 7 and 8).
3. Structural refactor of routes and repository into a generic event kind.
4. UI review top three.
5. Quick-log and undo.
