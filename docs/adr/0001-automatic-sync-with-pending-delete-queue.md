# ADR 0001: Automatic sync with a client-side pending-delete queue

Status: accepted 2026-12-12; step 1 (queue and automatic push) shipped in #145

## Context

Sync is manual today: "Sync to Cloud" and "Sync from Cloud". We want to remove
the need to press them: events upload in the background, and the app pulls when
it opens (see `docs/UI_REVIEW_2026-12-06.md`, sync card).

Deletes are the hazard:

- A local delete calls the cloud delete once, fire and forget. If it fails
  (offline), nothing remembers it.
- An edit is a delete of the old id plus a new event with a new id, so a failed
  delete also leaves the old event behind.
- Download adds every cloud event that is missing locally. A delete that never
  reached the cloud therefore reappears on the next pull, and after an offline
  edit the old and new events are both counted.
- The server has no tombstones: `DELETE` is a hard delete.

Manual sync hides this because people rarely pull straight after going offline.
Automatic pull would make it routine.

## Decision

Keep a persisted queue of cloud deletes that have not been confirmed, and make
every sync run drain it before anything else.

1. **Queue.** Deleting or editing an event while signed in adds its id to a
   `pendingDeletes` set per event kind (asthma, Ritalin, work) in localStorage,
   in addition to removing it locally. An id leaves the queue only when the
   cloud delete succeeds.
2. **Order.** A sync run does: flush deletes, upload unsynced events, then
   download. Runs are serialised, so triggers (save, startup, `online`,
   `visibilitychange`) never overlap.
3. **Pull filter.** Download ignores cloud events whose id is still in
   `pendingDeletes`, so an unconfirmed delete cannot resurrect an event.
4. **Lifecycle.** The queue is kept when the token changes or is cleared, unlike
   the synced-id sets. Signing in again to the same account (session expired,
   passkey, recovery) must still deliver deletes made in between, or they
   would reappear on the next pull; for another account the ids are harmless
   no-ops.
5. **Stalled requests.** A sync task that has not settled within 30 seconds is
   given up on, so one stalled request cannot block every later run. A 401
   during an automatic run shows "Session expired — reconnect".
6. **Rollout.** Expand, migrate, contract, in three steps:
   1. Frontend: pending-delete queue and automatic push. No backend change.
   2. Backend: additive tombstones (store one on delete, return a `deleted`
      list next to `events`). Old clients ignore the new field. Deploy before
      anything reads it.
   3. Frontend: reconcile removes only ids the server lists as deleted, then
      turn on automatic pull on open.

```mermaid
flowchart TD
    A[Trigger: save, startup, online, foreground] --> B{Signed in?}
    B -- no --> Z[Do nothing]
    B -- yes --> C[Wait for the running sync, if any]
    C --> D[Flush pendingDeletes to cloud]
    D -->|ok: remove id from queue| E[Upload unsynced events]
    D -->|failed: keep id queued| E
    E --> F[Download cloud events]
    F --> G[Drop cloud events whose id is queued]
    G --> H[Reconcile into local storage]
    H --> I[Update status: last synced, pending count]

    X[User deletes or edits an event] --> Y[Remove locally and add id to pendingDeletes]
    Y --> A
```

## Consequences

- A delete or edit made offline is retried until the cloud confirms it, so it
  cannot reappear.
- Because the queue drains before the upload and the pull, ordering problems
  between a delete and the upload of the same event disappear.
- Unsynced events deleted before they ever uploaded need no cloud delete, but
  queuing them is harmless (the delete is a no-op), so we do not special-case it.
- The queue is per device. A second device does not see a delete until the
  cloud has it; this is the existing behaviour of reconcile.

## Not decided here

- **Server tombstones (step 2 above).** Absence from the cloud would stop
  meaning "deleted", so a wrong or empty server response can no longer wipe
  local data, and a device that was offline for a while still learns of
  deletes. Open: retention (for example 90 days; a device offline for longer
  would resurrect events) and the API shape.
- **Restore from an older backup.** Tombstones do not fix this: they live in
  the same database, so an older backup predates them and deleted events
  return. Needs a separate answer.
- **Mass-removal guard.** Until step 3, reconcile still removes every synced
  local event missing from the cloud. If automatic pull is wanted before
  tombstones, add a guard that refuses large or total removals.
- **Open edit dialog during a pull.** A pull that removes the entry being
  edited makes the save a silent no-op.
- **Conflicting concurrent edits** on two devices (duplicates; work days are
  decided by timestamp).
