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
