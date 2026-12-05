# Work Hours Tracking Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add a "Work" tab where the user logs one hours total per day (or marks a whole day as vacation/sick), sees a month view, and sees whether they are above or below an average of 7.5 h per working day.

**Architecture:** A third event type, `work-events`, mirroring the Ritalin pattern end to end: pydantic model, `LogRepository` methods with JSON + SQLite dual-write, `/work-events` endpoints, localStorage + batch sync on the frontend. All month/balance/holiday logic is pure functions in new frontend modules; the DOM layer is thin.

**Tech Stack:** Flask + pydantic + SQLite (uv, pytest, ty); vanilla JS ES modules with JSDoc types checked by `tsc`; unit tests via Deno (`node:test`); Playwright E2E.

**Spec:** `docs/superpowers/specs/2026-12-05-work-hours-design.md`

## Global Constraints

- Target is 7.5 h per working day, a constant in `frontend/config.js`.
- One event per date: `{ id, date: "YYYY-MM-DD", timestamp, kind: "worked" | "vacation" | "sick", hours }`. `hours` is above 0 and at most 24 for `worked`, exactly 0 for `vacation`/`sick`. Client rounds to two decimals.
- Ids are random (`generateId`). Editing or clearing a day removes that date's events locally and by id in the cloud, then adds the new one. No upsert, no tombstones.
- Weekends and official Norwegian public holidays are automatic days off. 24 and 31 December are NOT special.
- Vacation/sick can only be marked on working days. Hours may still be logged on weekends and holidays; they count towards the total but the day adds nothing to the target.
- Earlier working days with no event count as 0 h against the target. Today counts only once it has a `worked` event. A future month has no balance (`null`).
- Part days are just fewer hours against a full 7.5 h day. No fraction field.
- The timer is NOT in this plan (separate later plan).
- Commit rules (`CLAUDE.md`): conventional commits, first line under 50 chars, no `Co-Authored-By` or attribution footer (this overrides any attribution reminder), tests in the same commit as the code they test, structural and behavioural changes in separate commits, run `./test.sh` (never `--fast`) before every commit, bump `CACHE` in `frontend/service-worker.js` (currently `asthma-tracker-v42`) on frontend changes, explicit types (no `var`), British English.
- The working tree already has uncommitted user changes in `backend/app/main.py` and `backend/app/sqlite_storage.py`, plus untracked files. Before editing those files run `git diff` on them. Stage only your own hunks (`git add -p`); run `git diff --cached --stat` before each commit.

## Review Focus

- A 31-day month must produce correct weekday and date strings regardless of the machine's timezone or DST changes (compute from UTC, never local-time `Date` arithmetic) — Task 2.
- Two events on the same date (concurrent edits on two devices) must not double count; the latest `timestamp` wins — Task 2.
- Hours typed with a Norwegian decimal comma (`7,5`) are accepted as 7.5; `""`, `abc`, `0`, `-1`, `25` are rejected — Task 2.
- Easter-derived holidays are correct across years (2025 Easter is 20 April, 2026 is 5 April) and 17 May on a Sunday is still a holiday — Task 2.
- Current month on the 1st with nothing logged: balance is 0, not −7.5; a month that is entirely in the future: balance is `null` — Task 2.
- Marking a day that already has hours as vacation replaces the hours; clearing a day returns it to empty and deletes its cloud event — Task 5.

---

### Task 1: SQLite storage for work events

**Files:**
- Modify: `backend/app/sqlite_storage.py` (table beside `ritalin_events` at ~line 184; methods beside `insert_ritalin_event` ~516, `delete_ritalin_event` ~545, `get_ritalin_events` ~654)
- Test: `backend/tests/test_sqlite_storage.py`

**Interfaces:**
- Produces: `WorkEventData` and `StoredWorkEvent` TypedDicts (fields `id, date, timestamp, kind, hours`; stored adds `received_at`); `SqliteStorage.insert_work_event(code: str, event: WorkEventData, received_at: str) -> None` (ignore duplicate id), `delete_work_event(code: str, event_id: str) -> None`, `get_work_events(code: str) -> list[StoredWorkEvent]`.

- [ ] **Step 1: Write failing tests** next to the existing ritalin storage tests, copying their fixtures: `test_insert_and_get_work_event_round_trips_all_fields` (insert `{id:"w1", date:"2026-12-01", timestamp:"2026-12-01T17:00:00", kind:"worked", hours:7.5}`; `get_work_events` returns it with `received_at`), `test_insert_work_event_ignores_duplicate_id`, `test_delete_work_event_removes_only_that_users_event`, `test_work_events_are_scoped_per_code`.
- [ ] **Step 2: Run** `cd backend && uv run pytest tests/test_sqlite_storage.py -k work -v`. Expected: FAIL (`AttributeError`).
- [ ] **Step 3: Implement** the table `work_events(id TEXT PRIMARY KEY, code TEXT NOT NULL, date, timestamp, kind TEXT CHECK(kind IN ('worked','vacation','sick')), hours REAL, received_at)` with an index on `code`, created with `IF NOT EXISTS` like the others, plus the three methods mirroring the ritalin ones.
- [ ] **Step 4: Run** the same command. Expected: PASS.
- [ ] **Step 5: Run `./test.sh`**, then commit `feat: add work events to sqlite storage`.

### Task 2: Pure work-hours logic (frontend)

**Files:**
- Create: `frontend/holidays.js`, `frontend/workHours.js`
- Modify: `frontend/types.d.ts` (add `WorkEvent`), `frontend/config.js` (add `WORK_TARGET_HOURS = 7.5`), `frontend/tracker.js` (widen the generic bound `UsageEvent | RitalinEvent` to include `WorkEvent` on `replaceEntry`, `removeEntriesOnDate`, `unsyncedEntries`, `reconcile`)
- Test: `frontend/test/workHours.test.js`, `frontend/test/holidays.test.js`

**Interfaces:**
- Produces (`holidays.js`): `norwegianHolidays(year: number): Map<string, string>` — date `"YYYY-MM-DD"` to holiday name. Twelve entries: 1 Jan, Maundy Thursday, Good Friday, Easter Sunday, Easter Monday, 1 May, 17 May, Ascension (Easter+39), Whit Sunday (Easter+49), Whit Monday (Easter+50), 25 Dec, 26 Dec.
- Produces (`workHours.js`):
  - `parseHours(text: string): number | null` — trims, accepts `,` or `.`, returns value rounded to two decimals when above 0 and at most 24, else `null`.
  - `calendarKind(date: string): 'workday' | 'weekend' | 'holiday'` — holiday takes precedence over weekend.
  - `latestEntryByDate(events: WorkEvent[]): Map<string, WorkEvent>` — latest `timestamp` wins per date.
  - `replaceDay(entries: WorkEvent[], event: WorkEvent): { entries: WorkEvent[], removedIds: string[] }` — removes every entry on `event.date` (via `removeEntriesOnDate`), then appends `event`.
  - `monthSummary(events: WorkEvent[], year: number, month: number, today: string): { days: DayRow[], totalHours: number, targetHours: number, balance: number | null }` where `month` is 1–12 and `DayRow = { date: string, weekday: number, calendar: 'workday' | 'weekend' | 'holiday', holidayName: string | null, entry: WorkEvent | null }`; `totalHours` sums `hours` of every day's entry (weekends included); `targetHours = 7.5 × counted days`; counted days are `workday` calendar days without a vacation/sick entry, dated before `today`, plus `today` only if it has a `worked` entry (whole month for a past month); `balance = totalHours − targetHours`, `null` when the month starts after `today`.

- [ ] **Step 1: Write failing tests.** `holidays.test.js`: `norwegianHolidays(2026)` has exactly twelve entries and contains `2026-04-02`, `2026-04-03`, `2026-04-05`, `2026-04-06`, `2026-05-14`, `2026-05-24`, `2026-05-25`, `2026-05-17`; `2025` contains `2025-04-17`, `2025-04-18`, `2025-04-20`, `2025-04-21`; `2026-12-24` and `2026-12-31` are absent. `workHours.test.js`: parse cases from Review Focus (`"7,5"`→7.5, `"7.25"`→7.25, `" 8 "`→8, and `""`, `"abc"`, `"0"`, `"-1"`, `"25"`→null); `calendarKind` for `2026-12-05` (weekend), `2026-12-25` (holiday), `2026-12-07` (workday), `2026-05-17` (holiday though Sunday); `latestEntryByDate` with two events on one date; `replaceDay` returns the removed ids and keeps other dates; `monthSummary` cases — December 2026 viewed on `2026-12-10` with 7.5 h logged on each of 1–4 and 7–9 and nothing on 10 gives `targetHours` 52.5 and `balance` 0; add a `worked` 7.5 on the 10th and target becomes 60; a vacation day on the 2nd removes it from the target; 5 h on Saturday the 5th raises `totalHours` without raising `targetHours`; viewing January 2027 on `2026-12-10` gives `balance` `null`; a past month counts every working day; a month length of 31 days in December and 28 in February 2027.
- [ ] **Step 2: Run** `deno test --allow-read frontend/test/*.test.js`. Expected: FAIL (modules missing).
- [ ] **Step 3: Implement** the modules. Holidays: Easter by the anonymous Gregorian algorithm; all date arithmetic with `Date.UTC` and `toISOString().slice(0, 10)`. Add JSDoc `@typedef` for `WorkEvent` and `DayRow`.
- [ ] **Step 4: Run** the Deno command and `cd frontend && node_modules/.bin/tsc`. Expected: PASS, no type errors.
- [ ] **Step 5: Run `./test.sh`**; commit the type-union widening on its own first as `refactor: widen event generics for work events` if it passes alone, then commit the rest as `feat: add work hours month logic`.

### Task 3: Backend work-event endpoints

**Files:**
- Modify: `backend/app/main.py` (model beside `RitalinEvent` ~line 93; endpoints after the ritalin ones ~line 800), `backend/app/repository.py` (methods beside the ritalin ones)
- Test: `backend/tests/test_work_events.py` (new, modelled on `backend/tests/test_ritalin_events.py`), `backend/tests/test_dual_write.py`

**Interfaces:**
- Consumes: `SqliteStorage.insert_work_event / delete_work_event / get_work_events` (Task 1).
- Produces: `WorkEvent(BaseEvent)` with `kind: Literal["worked","vacation","sick"]` and `hours: float` between 0 and 24 inclusive, with a model validator rejecting `worked` with `hours <= 0` and `vacation`/`sick` with `hours != 0`; `LogRepository.save_work_event`, `save_work_events_batch`, `get_work_events`, `delete_work_events(code, ids)` (JSON key `work_events`, SQLite dual-write like Ritalin); routes `POST /work-events`, `POST /work-events/batch` (20/min), `GET /work-events`, `DELETE /work-events` (body `{"ids": [...]}`), all `@require_auth()` with the same rate limits and responses as the Ritalin routes (`{"status":"saved"}`, `{"saved":N,"duplicates":M}`, `{"events":[...]}`, `{"deleted":N}`).

- [ ] **Step 1: Write failing tests** in `test_work_events.py` by mirroring each Ritalin test (auth required, save, batch, duplicates ignored, get, delete by ids, other users' events isolated, 400 on malformed payload) plus: `test_rejects_worked_event_with_zero_hours`, `test_rejects_vacation_event_with_hours`, `test_rejects_hours_above_24`, `test_rejects_unknown_kind`. In `test_dual_write.py` add one test that a saved work event lands in both the JSON file and SQLite, and that delete removes it from both.
- [ ] **Step 2: Run** `cd backend && uv run pytest tests/test_work_events.py -v`. Expected: FAIL (404 / missing model).
- [ ] **Step 3: Implement** the model, repository methods and routes by following the Ritalin code path. Keep the validation-error response format identical.
- [ ] **Step 4: Run** `uv run pytest tests/test_work_events.py tests/test_dual_write.py -v`. Expected: PASS.
- [ ] **Step 5: Run `./test.sh`** (includes `ty`); commit `feat: add work event endpoints`.

### Task 4: Frontend storage, API and sync for work events

**Files:**
- Modify: `frontend/config.js` (`WORK_KEY = 'work-entries'`, `WORK_SYNCED_IDS_KEY = 'work-synced-ids'`), `frontend/storage.js` (`loadWorkEntries`, `saveWorkEntries`, `loadWorkSyncedIds`, `saveWorkSyncedIds`, and reset the work synced ids in `clearSyncedIds`), `frontend/api.js` (`apiUploadWorkEvents`, `apiDownloadWorkEvents`, `apiDeleteWorkEvents`, same shapes as the Ritalin functions), `frontend/syncService.js` (upload, download/reconcile, `deleteWorkEventsFromCloud(ids)`, clear-local-data, and `initSyncService` gains `getWorkEntries`, `setWorkEntries`, `onWorkSynced`), `frontend/app.js` (pass the new callbacks; entries held in a `workEntries` variable loaded at start)
- Test: extend `frontend/test/tracker.test.js` with a `reconcile` test over `WorkEvent` shaped data (an event synced earlier and absent from the cloud is removed; an unsynced local event is kept); Playwright check in `backend/tests/test_frontend_e2e.py`

**Interfaces:**
- Consumes: `WorkEvent` type, widened generics (Task 2); endpoints (Task 3).
- Produces: `loadWorkEntries(): WorkEvent[]`, `saveWorkEntries(entries: WorkEvent[]): void`, `deleteWorkEventsFromCloud(ids: string[]): Promise<void>`.

- [ ] **Step 1: Write the failing tests** (reconcile test above; E2E: seed a work entry in localStorage with a token against the test server, trigger sync, and assert `GET /work-events` returns it — follow the existing Ritalin sync E2E for fixture style).
- [ ] **Step 2: Run** `./test.sh --frontend` and the Deno command. Expected: FAIL.
- [ ] **Step 3: Implement** by following each Ritalin touch point in `syncService.js` (lines ~361–437 upload/download, ~466 delete, ~276 clear-local-data, ~492 init). Extend the toast text helpers so a work-only sync does not report "0 events".
- [ ] **Step 4: Run** `./test.sh --frontend`. Expected: PASS.
- [ ] **Step 5: Bump `CACHE` to `asthma-tracker-v43`** if `holidays.js` and `workHours.js` are added to `ASSETS` (add them there too), run `./test.sh`, commit `feat: sync work events`.

### Task 5: Work tab UI

**Files:**
- Create: `frontend/workDialog.js` (day edit dialog: hours input, "Vacation", "Sick", "Clear")
- Modify: `frontend/index.html` (third tab button and `data-panel="work"` panel with month header and prev/next buttons, balance line, day list; the dialog markup), `frontend/ui.js` (`buildWorkMonthHtml(summary): string` pure builder plus `renderWorkMonth(summary)`), `frontend/app.js` (wire tab, month navigation, dialog save/clear using `replaceDay`, `removeEntriesOnDate`, `saveWorkEntries`, `deleteWorkEventsFromCloud`), `frontend/tracker.js` (`parseTabFromSearch` also returns `'work'`; update its return type), `frontend/styles.css`, `frontend/service-worker.js` (add `workDialog.js` to `ASSETS`, bump `CACHE` to `asthma-tracker-v44`)
- Test: `frontend/test/ui.test.js` (builder output), `frontend/test/tracker.test.js` (`parseTabFromSearch('?tab=work')`), `backend/tests/test_frontend_e2e.py` (log hours, refresh, still there)

**Interfaces:**
- Consumes: `monthSummary`, `replaceDay`, `parseHours` (Task 2); `loadWorkEntries`, `saveWorkEntries`, `deleteWorkEventsFromCloud` (Task 4).
- Produces: `buildWorkMonthHtml(summary: ReturnType<typeof monthSummary>): string` — one row per day with date, weekday, and either hours, "Holiday: <name>", "Weekend", "Vacation", "Sick" or an empty cell; a header showing total, target and balance formatted `+2.5 h` / `−1.0 h` (balance line omitted when `balance` is `null`). Weekend/holiday label wins in the row, and hours logged on such days are still shown.

- [ ] **Step 1: Write failing tests**: `buildWorkMonthHtml` for a summary with a worked day (contains `7.5`), a holiday (contains the holiday name), a vacation day, a Saturday with 5 h (contains both "Weekend" and `5`), positive balance (`+2.5 h`), negative (`−1.0 h`), and `null` balance (no balance element); `parseTabFromSearch('?tab=work')` is `'work'`; E2E: open the Work tab, tap a weekday, enter `7,5`, save, reload, the row shows 7.5 and the header total is 7.5 h; then mark the same day as vacation and the hours are gone and the target drops; then clear it and the row is empty.
- [ ] **Step 2: Run** the Deno command and `./test.sh --frontend`. Expected: FAIL.
- [ ] **Step 3: Implement** the markup, builder and wiring. Day tap opens the dialog prefilled from the day's entry; vacation/sick buttons are disabled on weekends and holidays; saving builds a `WorkEvent` with `generateId()`, `createTimestamp()`, calls `replaceDay`, saves, deletes `removedIds` from the cloud, re-renders. Month navigation steps one month and re-renders from the in-memory entries.
- [ ] **Step 4: Run** `./test.sh` (full, with `ty` and tsc). Expected: PASS.
- [ ] **Step 5: Visual verification (mandatory).** Serve with `cd frontend && python3 -m http.server 8765`, drive Playwright from `cd backend && .venv/bin/python3`, and open a screenshot of each state: empty current month; partly filled with positive balance; partly filled with negative balance; a past month (all working days counted); a future month (no balance line); month containing a public holiday, a weekend with hours, a vacation day and a sick day; the edit dialog open on a workday and on a weekend (vacation/sick disabled); desktop and mobile widths; and the Asthma and Ritalin tabs and sync section unchanged (sync not configured and configured). Say explicitly if any state could not be checked.
- [ ] **Step 6: Commit** `feat: add work hours tab`.

---

## Self-review

- **Spec coverage:** data model and validation → Tasks 1, 3; holidays, target, balance, today, future-month and weekend rules → Task 2; sync identity (revised) and cloud deletion → Tasks 3, 4, 5; UI states and visual checks → Task 5; timer is explicitly deferred per the spec's build order.
- **Type consistency:** `WorkEvent`, `monthSummary`, `replaceDay`, `parseHours`, `loadWorkEntries`, `saveWorkEntries`, `deleteWorkEventsFromCloud` and the `work_events` SQLite methods use the same names wherever they are consumed.
- **Review Focus:** each of the six lines is pinned by a test in Task 2 or Task 5 as noted.
