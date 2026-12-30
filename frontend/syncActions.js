// Sync logic across event kinds (asthma, Ritalin, work): what to upload, how to
// reconcile a download, and the messages to show. No DOM access; callers inject storage and API.
import { reconcile, unsyncedEntries } from './tracker.js';

/**
 * What sync needs to know about one kind of event, with the type of the
 * events hidden behind closures so the kinds can live in one array.
 *
 * @typedef {Object} EventKind
 * @property {keyof EventCounts} name
 * @property {() => PendingUpload} prepareUpload
 * @property {(token: string) => Promise<() => AppliedDownload>} download
 *   Fetches the cloud events; the returned function reconciles them into local storage.
 * @property {(token: string, ids: string[]) => Promise<void>} remove
 * @property {(ids: string[]) => void} queueDelete
 *   Remembers cloud deletes until the server confirms them.
 * @property {(token: string) => Promise<DeleteResult>} flushDeletes
 *   Sends queued deletes and keeps unconfirmed ids for the next run.
 * @property {() => void} clearLocal
 */

/**
 * @typedef {Object} PendingUpload
 * @property {number} count
 * @property {(token: string) => Promise<UploadResult>} upload
 * @property {() => void} markSynced
 */

/** @typedef {{ confirmed: number, remaining: number }} DeleteResult */

/** @typedef {{ added: number, removed: number }} AppliedDownload */

/** @typedef {{ asthma: number, ritalin: number, work: number }} EventCounts */

/**
 * @template {UsageEvent | RitalinEvent | WorkEvent} T
 * @typedef {Object} EventKindSpec
 * @property {keyof EventCounts} name
 * @property {(entries: T[]) => void} saveEntries
 * @property {() => Set<string>} loadSyncedIds
 * @property {(ids: Set<string>) => void} saveSyncedIds
 * @property {(token: string, events: T[]) => Promise<UploadResult>} apiUpload
 * @property {(token: string) => Promise<{ events: T[], deleted: string[] }>} apiDownload
 * @property {(token: string, ids: string[]) => Promise<void>} apiDelete
 * @property {() => Set<string>} loadPendingDeletes
 * @property {(ids: Set<string>) => void} savePendingDeletes
 */

/**
 * @template {UsageEvent | RitalinEvent | WorkEvent} T
 * @typedef {Object} EventKindBinding
 * @property {() => T[]} getEntries
 * @property {(entries: T[]) => void} setEntries
 * @property {(entries: T[]) => void} onSynced
 */

const noUpload = { successCount: 0, errorCount: 0 };

/**
 * @template {UsageEvent | RitalinEvent | WorkEvent} T
 * @param {EventKindSpec<T>} spec
 * @param {EventKindBinding<T>} binding
 * @returns {EventKind}
 */
export function makeEventKind(spec, { getEntries, setEntries, onSynced }) {
  return {
    name: spec.name,
    prepareUpload() {
      const syncedIds = spec.loadSyncedIds();
      const pending = unsyncedEntries(getEntries(), syncedIds);
      return {
        count: pending.length,
        upload: (token) => pending.length > 0 ? spec.apiUpload(token, pending) : Promise.resolve(noUpload),
        markSynced: () => spec.saveSyncedIds(new Set([...syncedIds, ...pending.map((e) => e.id)]))
      };
    },
    async download(token) {
      const { events: cloudEvents, deleted } = await spec.apiDownload(token);
      return () => {
        const pendingDeletes = spec.loadPendingDeletes();
        const events = cloudEvents.filter((e) => !pendingDeletes.has(e.id));
        const { entries, added, removed } = reconcile(getEntries(), events, new Set(deleted ?? []));
        if (added > 0 || removed > 0) {
          setEntries(entries);
          spec.saveEntries(entries);
          onSynced(entries);
        }
        spec.saveSyncedIds(new Set(events.map((e) => e.id)));
        return { added, removed };
      };
    },
    remove: (token, ids) => spec.apiDelete(token, ids),
    queueDelete: (ids) => spec.savePendingDeletes(new Set([...spec.loadPendingDeletes(), ...ids])),
    async flushDeletes(token) {
      const queued = spec.loadPendingDeletes();
      if (queued.size === 0) return { confirmed: 0, remaining: 0 };
      try {
        await spec.apiDelete(token, [...queued]);
      } catch (error) {
        console.error(`Failed to delete ${spec.name} events from cloud:`, error);
        return { confirmed: 0, remaining: queued.size };
      }
      const stillQueued = new Set([...spec.loadPendingDeletes()].filter((id) => !queued.has(id)));
      spec.savePendingDeletes(stillQueued);
      return { confirmed: queued.size, remaining: stillQueued.size };
    },
    clearLocal() {
      setEntries([]);
      spec.saveEntries([]);
    }
  };
}

/**
 * @param {EventCounts} counts
 * @returns {string}
 */
export function describeCombinedCount({ asthma, ritalin, work }) {
  const parts = [];
  if (asthma > 0) parts.push(`${asthma} asthma`);
  if (ritalin > 0) parts.push(`${ritalin} ritalin`);
  if (work > 0) parts.push(`${work} work`);
  const noun = (asthma + ritalin + work) === 1 ? 'event' : 'events';
  return `${parts.join(' + ')} ${noun}`;
}

/**
 * @param {EventCounts} added
 * @param {number} removed
 * @returns {string}
 */
export function describeDownload(added, removed) {
  const parts = [];
  if (added.asthma + added.ritalin + added.work > 0) parts.push(`Synced ${describeCombinedCount(added)} from cloud`);
  if (removed > 0) parts.push(`Removed ${removed} deleted on another device`);
  return parts.length === 0 ? 'Already in sync' : `✓ ${parts.join('. ')}`;
}

/**
 * @param {EventKind[]} kinds
 * @param {number[]} values  One value per kind, in order.
 * @returns {EventCounts}
 */
function countsByKind(kinds, values) {
  return kinds.reduce(
    (counts, kind, i) => ({ ...counts, [kind.name]: values[i] }),
    /** @type {EventCounts} */ ({ asthma: 0, ritalin: 0, work: 0 })
  );
}

/**
 * @param {EventKind[]} kinds
 * @returns {PendingUpload[]}
 */
export function pendingUploads(kinds) {
  return kinds.map((kind) => kind.prepareUpload());
}

/**
 * @param {PendingUpload[]} pending
 * @returns {boolean}
 */
export function hasNothingToUpload(pending) {
  return pending.every((p) => p.count === 0);
}

/**
 * @param {EventKind[]} kinds
 * @param {string} token
 * @returns {Promise<DeleteResult>}
 */
export async function flushAllDeletes(kinds, token) {
  const results = await Promise.all(kinds.map((kind) => kind.flushDeletes(token)));
  return {
    confirmed: results.reduce((sum, r) => sum + r.confirmed, 0),
    remaining: results.reduce((sum, r) => sum + r.remaining, 0)
  };
}

/**
 * Uploads the pending events and records them as synced. Rejects if any upload request fails.
 *
 * @param {EventKind[]} kinds
 * @param {PendingUpload[]} pending  One per kind, from {@link pendingUploads}.
 * @param {string} token
 * @returns {Promise<{success: boolean, message: string}>}
 */
export async function uploadPending(kinds, pending, token) {
  const results = await Promise.all(pending.map((p) => p.upload(token)));
  pending.forEach((p, i) => {
    if (results[i].errorCount === 0) p.markSynced();
  });

  const totalErrors = results.reduce((sum, r) => sum + r.errorCount, 0);
  const totalSuccess = results.reduce((sum, r) => sum + r.successCount, 0);

  if (totalErrors === 0) {
    const counts = countsByKind(kinds, results.map((r) => r.successCount));
    return { success: true, message: `✓ Synced ${describeCombinedCount(counts)} to cloud` };
  }
  const message = totalSuccess > 0
    ? `⚠ Synced ${totalSuccess} events, ${totalErrors} failed`
    : '✗ Sync failed. Check your connection.';
  return { success: false, message };
}

/**
 * Downloads every kind, then reconciles each into local storage. Rejects if any download fails,
 * before anything local has changed.
 *
 * @param {EventKind[]} kinds
 * @param {string} token
 * @param {() => boolean} [canApply] Asked after the downloads finish; when false nothing local changes.
 * @returns {Promise<string>} The message to show the user.
 */
export async function downloadAll(kinds, token, canApply = () => true) {
  const downloads = await Promise.all(kinds.map((kind) => kind.download(token)));
  if (!canApply()) return 'Skipped: busy editing';
  const applied = downloads.map((apply) => apply());
  return describeDownload(
    countsByKind(kinds, applied.map((a) => a.added)),
    applied.reduce((sum, a) => sum + a.removed, 0)
  );
}
