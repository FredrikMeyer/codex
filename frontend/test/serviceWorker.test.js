import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readdirSync, readFileSync } from 'node:fs';

const frontendDir = new URL('../', import.meta.url);

/** @returns {string[]} */
function precachedPaths() {
  const source = readFileSync(new URL('service-worker.js', frontendDir), 'utf8');
  const list = source.match(/const ASSET_PATHS = \[([\s\S]*?)\];/)?.[1] ?? '';
  return [...list.matchAll(/'([^']+)'/g)].map((match) => match[1]);
}

test('every frontend module is precached so the app loads offline', () => {
  const modules = readdirSync(frontendDir).filter((name) => name.endsWith('.js') && name !== 'service-worker.js');
  const missing = modules.filter((name) => !precachedPaths().includes(name));
  assert.deepEqual(missing, []);
});

test('every precached path exists', () => {
  const files = new Set(readdirSync(frontendDir));
  const unknown = precachedPaths().filter((path) => path !== '.' && !files.has(path));
  assert.deepEqual(unknown, []);
});

function worker(clients = []) {
  const listeners = {};
  const notifications = [];
  const opened = [];
  const self = {
    registration: {
      scope: 'https://example.org/codex/',
      showNotification: (title, options) => notifications.push({ title, ...options })
    },
    clients: { matchAll: async () => clients, openWindow: url => opened.push(url) },
    addEventListener: (type, handler) => { listeners[type] = handler; }
  };
  const source = readFileSync(new URL('service-worker.js', frontendDir), 'utf8');
  new Function('self', source)(self);
  async function tap(payload) {
    listeners.push({ data: { json: () => payload }, waitUntil() {} });
    let done;
    listeners.notificationclick({
      notification: { ...notifications.at(-1), close() {} },
      waitUntil(task) { done = task; }
    });
    await done;
  }
  return { tap, notifications, opened };
}

test('work push always opens the app scope for the original date', async () => {
  const { tap, opened, notifications } = worker();
  await tap({ kind: 'day', date: '2026-05-15', url: 'https://example.net/' });
  assert.deepEqual(opened, ['https://example.org/codex/?tab=work&date=2026-05-15&review=day']);
  assert.equal(notifications[0].title, 'Did you log your hours today?');
});

test('a private log reminder uses generic wording and focuses the existing app', async () => {
  const actions = [];
  const { tap, opened, notifications } = worker([{
    url: 'https://example.org/codex/',
    focus: () => actions.push('focused'),
    postMessage: message => actions.push(message.search)
  }]);
  await tap({ kind: 'ritalin', body: 'Private' });
  assert.deepEqual(actions, ['focused', '?tab=ritalin&review=log']);
  assert.equal(opened.length, 0);
  assert.doesNotMatch(notifications[0].title + notifications[0].body, /ritalin|private|dose/i);
});
