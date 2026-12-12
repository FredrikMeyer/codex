import { test } from 'node:test';
import assert from 'node:assert/strict';
import { createSerialQueue } from '../syncQueue.js';

/** @returns {{ promise: Promise<void>, resolve: () => void }} */
function deferred() {
  /** @type {() => void} */
  let resolve = () => {};
  const promise = new Promise((r) => { resolve = () => r(); });
  return { promise, resolve };
}

test('runs tasks one at a time in the order they were queued', async () => {
  const enqueue = createSerialQueue();
  const log = /** @type {string[]} */ ([]);
  const gate = deferred();
  const first = enqueue(async () => { log.push('first start'); await gate.promise; log.push('first end'); });
  const second = enqueue(async () => { log.push('second start'); log.push('second end'); });
  await Promise.resolve();
  assert.deepEqual(log, ['first start']);
  gate.resolve();
  await Promise.all([first, second]);
  assert.deepEqual(log, ['first start', 'first end', 'second start', 'second end']);
});

test('resolves each call with its own task result', async () => {
  const enqueue = createSerialQueue();
  const results = await Promise.all([enqueue(async () => 1), enqueue(async () => 'two')]);
  assert.deepEqual(results, [1, 'two']);
});

test('a rejected task rejects its caller and does not block the next task', async () => {
  const enqueue = createSerialQueue();
  const failing = enqueue(async () => { throw new Error('boom'); });
  const next = enqueue(async () => 'ok');
  await assert.rejects(failing, /boom/);
  assert.equal(await next, 'ok');
});

test('a task that never settles times out and does not block the next task', async () => {
  const enqueue = createSerialQueue(20);
  const hung = enqueue(() => new Promise(() => {}));
  const next = enqueue(async () => 'ok');
  await assert.rejects(hung, /timed out/);
  assert.equal(await next, 'ok');
});
