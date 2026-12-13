# Automatic Push with Pending-Delete Queue Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Events upload in the background after every local change, and cloud deletes are remembered until the server confirms them, so no manual "Sync to Cloud" is needed.

**Architecture:** Per-kind pending-delete sets (pure logic in `syncActions.js`, persisted by `storage.js`) are flushed first on every sync run. A serial queue (`syncQueue.js`) makes manual and automatic runs one-at-a-time. `syncService.js` stays the only I/O layer and adds the triggers. This is step 1 of the ADR; automatic pull and tombstones are out of scope.

**Tech Stack:** Vanilla ES modules, `node:test` run with Deno, `tsc` JSDoc checking, Playwright E2E in `backend/tests/test_frontend_e2e.py`.

**Spec:** `docs/adr/0001-automatic-sync-with-pending-delete-queue.md` (decision points 1, 2, 3, 4 and rollout step 1)

## Global Constraints

- Run `./test.sh` (never `--fast`) before every commit; unit tests commit with the code they test.
- Bump `CACHE` in `frontend/service-worker.js` in every commit that changes a frontend asset (currently `asthma-tracker-v59`; use v60, v61, ...).
- Every new `.js` module goes into `ASSET_PATHS` in `frontend/service-worker.js` (enforced by `test/serviceWorker.test.js`).
- Conventional commits, first line under 50 characters, no Co-Authored-By line.
- Keep JSDoc types accurate (`tsc` runs in `./test.sh`); keep logic pure, I/O only in `storage.js` and `syncService.js`.
- Existing exported names (`deleteEventsFromCloud`, `deleteRitalinEventsFromCloud`, `deleteWorkEventsFromCloud`) stay as they are.
- Manual "Sync to Cloud" and "Sync from Cloud" buttons and their toasts keep working; automatic runs show no toast on success or failure.
- Out of scope: automatic pull, server tombstones, the mass-removal guard, a "last synced" indicator, moving the sync card.

## Review Focus

- A cloud delete that failed (server error) must not let the event reappear after "Sync from Cloud". Tested in Task 1 and Task 3.
- A queued delete must survive a page reload and still be flushed. Tested in Task 3 (E2E).
- Overlapping triggers (save, `online`, foreground) must never run two syncs at once, and a failing run must not block the next. Tested in Task 2.
- Disconnecting or changing the token must drop the queue (ids belong to one account). Tested in Task 3 (E2E).
- Going offline must not produce error toasts from automatic runs. Checked manually in Task 4.

---

### Task 1: Pending-delete queue on the event kind

**Files:**
- Modify: `frontend/syncActions.js`
- Modify: `frontend/test/syncActions.test.js`
- Modify: `frontend/service-worker.js` (bump `CACHE` to v60)

**Interfaces:**
- Produces:
  - `EventKindSpec` gains `loadPendingDeletes: () => Set<string>` and `savePendingDeletes: (ids: Set<string>) => void`.
  - `EventKind` gains `queueDelete: (ids: string[]) => void` (adds to the persisted set) and `flushDeletes: (token: string) => Promise<number>` (sends one `apiDelete` for all queued ids; on success empties the set; on failure keeps it and does not throw; resolves to the number of ids still queued).
  - `flushAllDeletes(kinds: EventKind[], token: string): Promise<number>` sums `flushDeletes` over the kinds.
  - `EventKind.download` drops cloud events whose id is queued before reconciling, and records the filtered ids as synced.

- [ ] **Step 1: Extend `fakeKind` in `test/syncActions.test.js`** with `pendingDeletes` state, `loadPendingDeletes`/`savePendingDeletes`, and an `apiDelete` that records its calls and throws when the option `deleteFails` is true. Existing tests must still pass.
- [ ] **Step 2: Write failing tests** (table-driven where it reads well):
  - `queueDelete adds ids to the persisted set without duplicates`
  - `flushDeletes sends all queued ids in one request and empties the queue` (expect one call, remaining `0`)
  - `flushDeletes keeps queued ids and resolves to the remaining count when the cloud delete fails` (expect no throw, remaining `2`)
  - `flushDeletes makes no request when nothing is queued`
  - `download does not re-add a cloud event whose delete is still queued` (cloud has `a` and `b`, `a` queued: local gets only `b`)
  - `flushAllDeletes sums remaining ids across kinds`
- [ ] **Step 3: Run `deno test --allow-read frontend/test/syncActions.test.js`**; expect the new tests to FAIL.
- [ ] **Step 4: Implement** the interface above in `makeEventKind` and `flushAllDeletes`, plus the typedef changes. `syncService.js` needs the two new spec fields to type-check: pass `() => new Set()` and a no-op saver for now (replaced in Task 3).
- [ ] **Step 5: Run `./test.sh`**; expect all green.
- [ ] **Step 6: Commit** `feat: queue cloud deletes until confirmed`

---

### Task 2: Serial queue for sync runs

**Files:**
- Create: `frontend/syncQueue.js` (header comment: runs async tasks strictly one at a time)
- Create: `frontend/test/syncQueue.test.js`
- Modify: `frontend/service-worker.js` (add `'syncQueue.js'` to `ASSET_PATHS`, bump `CACHE` to v61)

**Interfaces:**
- Produces: `createSerialQueue(): <T>(task: () => Promise<T>) => Promise<T>`. Each task starts only after the previous one has settled; the returned promise resolves or rejects with that task's own result; a rejection does not stop later tasks.

- [ ] **Step 1: Write failing tests** in `test/syncQueue.test.js`:
  - `runs tasks one at a time in the order they were queued` (record start and end events from tasks that await a manually resolved promise; expect no interleaving)
  - `resolves each call with its own task's result`
  - `a rejected task rejects its caller and does not block the next task`
- [ ] **Step 2: Run `deno test --allow-read frontend/test/syncQueue.test.js`**; expect FAIL (module missing).
- [ ] **Step 3: Implement `createSerialQueue`** by chaining on a module-private promise that never rejects.
- [ ] **Step 4: Run `./test.sh`**; expect all green (including `serviceWorker.test.js`).
- [ ] **Step 5: Commit** `feat: serial queue for sync runs`

---

### Task 3: Persist the queue and push automatically

**Files:**
- Modify: `frontend/config.js` (three keys: `ASTHMA_PENDING_DELETES_KEY = 'asthma-pending-deletes'`, `RITALIN_PENDING_DELETES_KEY = 'ritalin-pending-deletes'`, `WORK_PENDING_DELETES_KEY = 'work-pending-deletes'`)
- Modify: `frontend/storage.js` (`loadAsthmaPendingDeletes`/`saveAsthmaPendingDeletes` and the Ritalin and work equivalents, same shape as the synced-id pairs; clear all three whenever `setToken` or `clearToken` runs)
- Modify: `frontend/syncService.js`
- Modify: `frontend/asthmaTab.js` and `frontend/ritalinTab.js` (call `requestAutoSync()` after saving a new entry, in the save-button handlers)
- Modify: `frontend/service-worker.js` (bump `CACHE` to v62)
- Test: `backend/tests/test_frontend_e2e.py`

**Interfaces:**
- Consumes: `kind.queueDelete`, `kind.flushDeletes`, `flushAllDeletes` (Task 1); `createSerialQueue` (Task 2).
- Produces: `requestAutoSync(): void` exported from `syncService.js`.

- [ ] **Step 1: Rename `clearSyncedIds` in `storage.js` to `clearAccountSyncState`** and update its comment. Run `./test.sh`, commit alone as `refactor: rename account sync reset` (structural).
- [ ] **Step 2: Write failing E2E tests** modelled on the setup in `test_sync_token_flow_with_backend`:
  - `test_new_entry_uploads_without_pressing_sync`: sign in, save an entry, poll `GET /events` with the token until it appears; the "Sync to Cloud" button is never clicked.
  - `test_failed_cloud_delete_is_retried_and_not_resurrected`: sign in, save an entry, wait until it is in the cloud; make `DELETE /events` fail (`page.route`), delete the entry in the UI; click "Sync from Cloud" and assert the entry is not listed; reload the page; remove the route; dispatch `online` on `window`; poll `GET /events` until it is empty.
  - `test_disconnect_clears_pending_deletes`: with a queued delete present in localStorage, disconnect; assert the three pending-delete keys are gone.
- [ ] **Step 3: Run the new tests with `./test.sh --frontend`**; expect FAIL.
- [ ] **Step 4: Persist** by wiring the new storage functions into the three `eventKindSpecs` in `syncService.js` (replacing the Task 1 placeholders).
- [ ] **Step 5: Route deletes through the queue.** `deleteFromCloud(spec, ids)` returns early when there is no token or no ids (as today); otherwise it calls `queueDelete(ids)` on the kind named `spec.name` and then `requestAutoSync()`. Work-day changes that remove nothing must still call `requestAutoSync()` so the new work event uploads (call it from `deleteWorkEventsFromCloud` regardless of ids).
- [ ] **Step 6: Add the automatic run.** In `syncService.js`: `const enqueueSync = createSerialQueue()`. `requestAutoSync()` is a no-op if a run is already queued but not started (module-level flag), otherwise enqueues `autoPush()`. `autoPush()` returns immediately when there is no token or `navigator.onLine` is false; otherwise it runs `flushAllDeletes`, then `pendingUploads`/`uploadPending` if anything is pending, then `refreshBackendStatus()`. It catches every error, logs it with `console.error`, and shows no toast.
- [ ] **Step 7: Put the manual buttons on the same queue.** `syncToCloud` and `syncFromCloud` wrap their bodies in `enqueueSync` and call `flushAllDeletes` first, keeping their toasts and button states.
- [ ] **Step 8: Add triggers** in `initSyncService`: call `requestAutoSync()` once at the end (startup), on `window` `online`, and in a `document` `visibilitychange` listener when visible. Add the two `requestAutoSync()` calls in the asthma and Ritalin save handlers.
- [ ] **Step 9: Run `./test.sh`** (full, with type checking); expect all green, including the three new E2E tests.
- [ ] **Step 10: Commit** `feat: push events automatically`

---

### Task 4: Verify end to end

- [ ] **Step 1:** Run `./test.sh`; expect all backend, E2E, `deno` and `tsc` checks green.
- [ ] **Step 2: Manual offline check** (Review Focus 5): serve the app, sign in, go offline in the browser, log and delete an entry, confirm no error toast appears; go back online and confirm the cloud matches.
- [ ] **Step 3:** No visual change is made, so no screenshots are required. State that in the PR description.
- [ ] **Step 4:** Update the status line in `docs/adr/0001-automatic-sync-with-pending-delete-queue.md` to "accepted, step 1 implemented" in a separate docs commit; push only after the user approves.
