import { test } from 'node:test';
import assert from 'node:assert/strict';
import {
  describeCombinedCount,
  describeDownload,
  downloadAll,
  hasNothingToUpload,
  makeEventKind,
  pendingUploads,
  uploadPending
} from '../syncActions.js';

/**
 * A fake asthma-shaped event kind backed by in-memory state.
 * @param {{ name?: 'asthma' | 'ritalin' | 'work', local?: any[], cloud?: any[], syncedIds?: string[], uploadResult?: UploadResult }} [options]
 */
function fakeKind({ name = 'asthma', local = [], cloud = [], syncedIds = [], uploadResult = { successCount: 0, errorCount: 0 } } = {}) {
  const state = { entries: local, saved: /** @type {any[] | null} */ (null), syncedIds: new Set(syncedIds), uploaded: /** @type {any[] | null} */ (null), notified: /** @type {any[] | null} */ (null) };
  const kind = makeEventKind({
    name,
    saveEntries: (entries) => { state.saved = entries; },
    loadSyncedIds: () => state.syncedIds,
    saveSyncedIds: (ids) => { state.syncedIds = ids; },
    apiUpload: async (_token, events) => {
      state.uploaded = events;
      return uploadResult;
    },
    apiDownload: async () => ({ events: cloud }),
    apiDelete: async () => {}
  }, {
    getEntries: () => state.entries,
    setEntries: (entries) => { state.entries = entries; },
    onSynced: (entries) => { state.notified = entries; }
  });
  return { kind, state };
}

const ev = (id) => ({ id, date: '2026-12-01', timestamp: '2026-12-01T08:00:00Z', count: 1 });

test('describeCombinedCount names each kind that has events', () => {
  assert.equal(describeCombinedCount({ asthma: 2, ritalin: 0, work: 3 }), '2 asthma + 3 work events');
});

test('describeCombinedCount uses the singular for one event', () => {
  assert.equal(describeCombinedCount({ asthma: 0, ritalin: 1, work: 0 }), '1 ritalin event');
});

test('describeDownload reports already in sync when nothing changed', () => {
  assert.equal(describeDownload({ asthma: 0, ritalin: 0, work: 0 }, 0), 'Already in sync');
});

test('describeDownload reports both added and removed events', () => {
  assert.equal(
    describeDownload({ asthma: 1, ritalin: 0, work: 0 }, 2),
    '✓ Synced 1 asthma event from cloud. Removed 2 deleted on another device'
  );
});

test('pendingUploads counts only events not yet synced', () => {
  const { kind } = fakeKind({ local: [ev('a'), ev('b')], syncedIds: ['a'] });
  const [pending] = pendingUploads([kind]);
  assert.equal(pending.count, 1);
});

test('hasNothingToUpload is true when every kind is fully synced', () => {
  const { kind } = fakeKind({ local: [ev('a')], syncedIds: ['a'] });
  assert.equal(hasNothingToUpload(pendingUploads([kind])), true);
});

test('hasNothingToUpload is false when any kind has unsynced events', () => {
  const synced = fakeKind({ local: [ev('a')], syncedIds: ['a'] });
  const unsynced = fakeKind({ name: 'work', local: [ev('b')] });
  assert.equal(hasNothingToUpload(pendingUploads([synced.kind, unsynced.kind])), false);
});

test('uploadPending uploads only unsynced events and marks them synced', async () => {
  const { kind, state } = fakeKind({ local: [ev('a'), ev('b')], syncedIds: ['a'], uploadResult: { successCount: 1, errorCount: 0 } });
  const message = await uploadPending([kind], pendingUploads([kind]), 'token');
  assert.deepEqual(state.uploaded?.map((e) => e.id), ['b']);
  assert.deepEqual([...state.syncedIds].sort(), ['a', 'b']);
  assert.equal(message, '✓ Synced 1 asthma event to cloud');
});

test('uploadPending skips the request for a kind with nothing pending', async () => {
  const idle = fakeKind({ local: [ev('a')], syncedIds: ['a'] });
  const busy = fakeKind({ name: 'work', local: [ev('b')], uploadResult: { successCount: 1, errorCount: 0 } });
  const kinds = [idle.kind, busy.kind];
  const message = await uploadPending(kinds, pendingUploads(kinds), 'token');
  assert.equal(idle.state.uploaded, null);
  assert.equal(message, '✓ Synced 1 work event to cloud');
});

test('uploadPending reports partial failure with counts', async () => {
  const { kind } = fakeKind({ local: [ev('a')], uploadResult: { successCount: 2, errorCount: 1 } });
  assert.equal(await uploadPending([kind], pendingUploads([kind]), 'token'), '⚠ Synced 2 events, 1 failed');
});

test('uploadPending reports total failure', async () => {
  const { kind } = fakeKind({ local: [ev('a')], uploadResult: { successCount: 0, errorCount: 1 } });
  assert.equal(await uploadPending([kind], pendingUploads([kind]), 'token'), '✗ Sync failed. Check your connection.');
});

test('downloadAll adds cloud events, saves them and notifies the view', async () => {
  const { kind, state } = fakeKind({ local: [ev('a')], cloud: [ev('a'), ev('b')], syncedIds: ['a'] });
  const message = await downloadAll([kind], 'token');
  assert.deepEqual(state.entries.map((e) => e.id), ['a', 'b']);
  assert.deepEqual(state.saved?.map((e) => e.id), ['a', 'b']);
  assert.deepEqual(state.notified?.map((e) => e.id), ['a', 'b']);
  assert.deepEqual([...state.syncedIds].sort(), ['a', 'b']);
  assert.equal(message, '✓ Synced 1 asthma event from cloud');
});

test('downloadAll removes synced events deleted on another device', async () => {
  const { kind, state } = fakeKind({ local: [ev('a'), ev('b')], cloud: [ev('a')], syncedIds: ['a', 'b'] });
  const message = await downloadAll([kind], 'token');
  assert.deepEqual(state.entries.map((e) => e.id), ['a']);
  assert.equal(message, '✓ Removed 1 deleted on another device');
});

test('downloadAll keeps local events that were never uploaded', async () => {
  const { kind, state } = fakeKind({ local: [ev('new')], cloud: [], syncedIds: [] });
  await downloadAll([kind], 'token');
  assert.deepEqual(state.entries.map((e) => e.id), ['new']);
});

test('downloadAll leaves storage and the view alone when already in sync', async () => {
  const { kind, state } = fakeKind({ local: [ev('a')], cloud: [ev('a')], syncedIds: ['a'] });
  const message = await downloadAll([kind], 'token');
  assert.equal(state.saved, null);
  assert.equal(state.notified, null);
  assert.equal(message, 'Already in sync');
});

test('downloadAll changes nothing locally when one download fails', async () => {
  const good = fakeKind({ local: [], cloud: [ev('a')] });
  const failing = makeEventKind({
    name: 'work',
    saveEntries: () => {},
    loadSyncedIds: () => new Set(),
    saveSyncedIds: () => {},
    apiUpload: async () => ({ successCount: 0, errorCount: 0 }),
    apiDownload: async () => { throw new Error('offline'); },
    apiDelete: async () => {}
  }, { getEntries: () => [], setEntries: () => {}, onSynced: () => {} });
  await assert.rejects(downloadAll([good.kind, failing], 'token'), /offline/);
  assert.deepEqual(good.state.entries, []);
});

test('clearLocal empties the entries in memory and in storage', () => {
  const { kind, state } = fakeKind({ local: [ev('a')] });
  kind.clearLocal();
  assert.deepEqual(state.entries, []);
  assert.deepEqual(state.saved, []);
});
