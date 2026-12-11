# Codebase Review – 2026-12-07 (updated 2026-12-11)

The original review (2026-12-07) was a read-through of structure, `main.py`, `repository.py`, the SQLite migration plan, `IDEAS.md` and the UI review. This update re-checks every item against `main` as of 2026-12-11 by reading the code, `git log` and the production host. It is not a verified audit: the app was not exercised beyond the test suite (317 passed, 2 skipped on the last full run, which includes #144) and the deploy checks below.

Status markers: ✅ done, 🟡 partly done, ⬜ open.

## What changed since 2026-12-07

- ✅ **SQLite migration finished (Steps 1–9).** Repositories use SQLite only; the JSON dual-write, `storage.py`, `migrate.py`, `cleanup_tokens.py`, the start-up migrations and `DATA_FILE` / `ASTHMA_DATA_FILE` are gone (#125–#130). Each step was deployed and checked with `./host-info.sh` and the app logs before the next merge.
- ✅ **Daily SQLite snapshots** inside the app (`backup.py`, `backup_scheduler.py`) replace the JSON backup, and a header warning triangle shows when no recent backup exists (`/status`).
- ✅ **Cloud sync card is collapsible** (#122).
- ✅ **Flaky Playwright tests fixed** (#131). The cause was the test `FrontendServer`, not the app: a single-threaded server with a backlog of 5 dropped some of the browser's parallel module requests, so `app.js` never ran. It now uses `ThreadingHTTPServer`. The E2E file went from failing in about 4 of 7 runs to 12 clean runs in a row.
- ✅ **New operator tooling:** `./host-info.sh` prints image revision, health and uptimes as JSON (documented in `CLAUDE.md` by #133).
- ✅ **Last unused legacy-token methods removed** from `SqliteStorage` (#132), and `host-info.sh` is documented in `CLAUDE.md` (#133). No PRs from this work remain open.
- ✅ **Frontend split into smaller modules (#140–#144).** Details under Cleanup item 6.

## Cleanup

1. ⬜ **Routes and repository methods are written three times.** Still true, and now unblocked.
   - `create_app()` is about 910 lines in a 1,068-line `main.py`. `/events`, `/ritalin-events` and `/work-events` each have `POST`, `POST batch`, `GET` and `DELETE` (12 routes, near-copies).
   - `LogRepository` (in a 183-line `repository.py`) still repeats `save_*_batch`, `save_*`, `get_*` and `delete_*` per event type.
   - A fourth event type still means touching about 8 places.
   - Proposal unchanged: a generic event-kind registry (pydantic model, table, route factory), as a structural-only commit. The precondition ("after the dual-write is removed") is now met.

2. ✅ **The SQLite migration is complete.** See above and `archive/SQLITE_MIGRATION_PLAN.md`.
   - Remaining residue, deliberately left for its own change: the `codes.token` column and the read paths that still honour plaintext tokens (`get_code_for_token`, the `legacy` flag in the session list). Production has 0 codes with a plaintext token (checked 2026-12-10).
   - The old `storage.json`, `storage.migrated` and a `.bak` file remain on the host as an archive; nothing reads or writes them. The host's `docker-compose.prod.yml` still has an unused `DATA_FILE` line.

3. ✅ **Repo hygiene.** Done (#136 and direct doc commits).
   - ✅ `backend/coverage.xml` is untracked and ignored.
   - ✅ `codex.db*` and a root `storage.json` are ignored (the old `codex-*.db` pattern didn't match them).
   - ✅ `pytest`, `pytest-cov`, `pytest-playwright` and `requests` are in the `dev` group. The Dockerfile already used `--no-dev`, so the production image dropped them: **325 MB to 178 MB on the host (-45%)**; 114 MB to 64 MB compressed in the registry (linux/amd64). Measured on the images built from #132 and #136.
   - ✅ Stale `storage.json` backup advice is fixed in `DEPLOYMENT.md`, `DEPLOY.md` and `DEPLOYMENT_DOCKER.md`: they now describe the daily snapshots, `./fetch-db.sh` and a restore that clears the `-wal` and `-shm` files. (`IMPLEMENTATION_PLAN.md` still mentions `storage.json`, but it is a finished plan.)
   - ✅ The untracked `testbb.sh` was deleted.

4. ✅ **Docs sprawl.** `docs/` went from 21 files to 8, plus `archive/` (10 files) and `superpowers/`.
   - Archived to `docs/archive/`: `IMPLEMENTATION_PLAN`, `EVENT_LOG_PLAN`, `VISUALISATION_PLAN`, `TYPE_CHECKING_SETUP`, `SQLITE_MIGRATION_PLAN`, `auth-token-rollout`, `passkey-management-recovery-plan` and `security-review` (an April snapshot that no longer matches the auth design).
   - Deployment: `DEPLOY.md` (prebuilt GHCR images) and `AUTOMATED_DEPLOYMENT_SETUP.md` (Tailscale CI/CD) are the live guides. `DEPLOYMENT.md` (bare-metal systemd) and `DEPLOYMENT_DOCKER.md` (build on the server) are archived, after moving the still-valid ProxyFix and nginx-headers explanation into `DEPLOY.md`.
   - Testing: `TESTING_SETUP`, `TEST_COMMANDS` and `FRONTEND_TESTS` were deleted. Most of their content was stale (Python 3.12, a `backend-ci.yml` that doesn't exist, "8 Playwright tests"), so `DEVELOPMENT.md`'s Testing section was rewritten from the current `test.sh`, `ci.yml` and test fixtures instead of merged line by line.
   - `passkey-plan.md` stays in `docs/`, although the original review listed it as finished: it describes the live passkey design, not a to-do list.
   - Also fixed: broken `DEPLOY.md` links in both READMEs, and a broken API link in `DEVELOPMENT.md`.
   - ⬜ Still open: `AUTOMATED_DEPLOYMENT_SETUP.md` and `DEPLOY.md` still overlap a little on the CI/CD pipeline.

5. 🟡 **Config defaults.**
   - ✅ The legacy `ASTHMA_DATA_FILE` env name is gone with `DATA_FILE`. `create_app(db_file)` now reads only `DB_FILE`.
   - ⬜ `WEBAUTHN_RP_ID` and `WEBAUTHN_ORIGIN` still default to `fredrikmeyer.net`.
   - ⬜ `ALLOWED_ORIGINS` still defaults to `*` while `supports_credentials=True`.
   - ⬜ Still no failure when `PRODUCTION` is true and these are unset. (The one such check that exists: in production, `/status` reports `backup_not_configured` when `BACKUP_DIR` is unset.)

6. ✅ **Frontend.** Done in #140–#144, as structural-only commits.
   - `syncService.js` went from 698 to 371 lines. Upload, download and reconcile logic moved to `syncActions.js` (181 lines, no DOM access, 17 unit tests). The recovery-code flow moved to `recoveryUi.js` (92) and the passkey and session lists to `passkeysUi.js` (185).
   - The three copies of the asthma/Ritalin/work sync code (9 module variables, 10 `initSyncService` options) are now one event-kind descriptor per kind.
   - `app.js` went from 404 to 73 lines. Each tab has its own module: `asthmaTab.js` (181), `ritalinTab.js` (125), `workTab.js` (65). `dates.js` and `csv.js` (4 unit tests) hold the shared date and CSV helpers.
   - Found on the way: the service worker precaches an explicit file list, and `report.js` was missing from it, so a failed module import could stop the whole app offline. Fixed, and `test/serviceWorker.test.js` now fails if any frontend module is missing from the list.
   - ⬜ Not done: the modules still use module-level state and read the DOM when imported. The Model/Msg/update/view/effects direction discussed for the frontend has not been started. `syncService.js` still holds connection and token actions, status rendering and the `initSyncService` wiring.
   - Not checked: offline loading in a real browser. Only the precache list is tested.

## Bad patterns

- ⬜ The service-worker `CACHE` is still bumped by hand (now `v59`, was `v47`), and the precache list in the same file is hand-written too (now guarded by a test). Derive both from the files on disk, or from a content hash.
- ⬜ Sync is manual with no visible conflict story, and there are no tombstones or `deleted_at` anywhere in the code. Whether a delete can be resurrected by another device syncing down is still unchecked.
- ⬜ `/test-protected` is still a production route (`main.py`). Remove it or gate it behind a debug flag. Note that `test_token_validation.py` uses it, so the tests need a test-only route instead.
- ⬜ `backend/tests/test_frontend_e2e.py` has grown to about 1,550 lines (was 1,300). Split it by tab and share fixtures.
- ⬜ **Indexes: checked, and the answer is no.** `asthma_events` and `ritalin_events` have only the primary key on `id`, with no index on `code` or `(code, date)`. `work_events` has one on `code` only. Every per-user read scans the table. This is harmless at household scale but cheap to fix with `CREATE INDEX IF NOT EXISTS`.

## Open work already written down

- `UI_REVIEW_2026-12-06.md`. Of the top three: 🟡 (1) the sync card is now collapsible, but sync still sits above "Log usage"; ⬜ (2) the five equal-weight sign-in buttons are not demoted and no "Other ways to sign in" grouping exists; ⬜ (3) the work tab is not densified. Also still open: the page title "Asthma Medicine Tracker" (`index.html`) and `text-transform: uppercase` in `styles.css`.
- `IDEAS.md`, best value for effort. None of these has landed in `git log`:
  - quick-log button
  - undo-delete toast
  - weekly rescue-dose threshold chart (GINA: more than 2 per week)
  - JSON backup and restore (less pressing now that the server takes daily snapshots, but it still gives a client-side round trip)
  - sync status indicator (the new header triangle reports backend health, not sync state)
  - dark/light theme fix (`color-scheme: light dark` with only a dark palette)

## New ideas

- Work hours: overtime carry-over across months, Norwegian holiday calendar integration, CSV export for timesheets.
- Ritalin reminder (web push or `.ics` feed).
- Time-limited read-only share link for the doctor.
- Structured logs and a failed-sync counter, so `fetch-app-logs.sh` is needed less. `host-info.sh` already covers the "what is deployed and is it healthy" half.
- Add a CI check that fails on dead code (for example `vulture` or ruff's unused-code rules), since this migration left several unused methods behind that only a manual search found.

## Suggested order

1. ✅ ~~Replace dual-write with a daily SQLite backup~~ (done).
2. Housekeeping: ✅ ignores, `dev` dependencies, stale backup docs and `testbb.sh` are done; ✅ docs are tidied; ⬜ add the missing indexes remains.
3. Production config hardening (WEBAUTHN, CORS) and removing `/test-protected`.
4. Structural refactor of routes and repository into a generic event kind (now unblocked).
5. UI review top three (items 2 and 3 remain).
6. Quick-log and undo.
