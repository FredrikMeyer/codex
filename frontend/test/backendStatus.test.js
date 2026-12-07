import { test } from 'node:test';
import assert from 'node:assert/strict';
import { backendWarning } from '../backendStatus.js';

test('backendWarning shows nothing when the backend is healthy', () => {
  assert.equal(backendWarning({ ok: true, problems: [] }), null);
});

test('backendWarning shows nothing before a status has been fetched', () => {
  assert.equal(backendWarning(null), null);
});

test('backendWarning shows nothing when not ok but no problems are described', () => {
  assert.equal(backendWarning({ ok: false, problems: [] }), null);
});

test('backendWarning names a single problem in its label', () => {
  const warning = backendWarning({
    ok: false,
    problems: [{ code: 'backup_missing', message: 'No database backups found' }]
  });
  assert.deepEqual(warning, {
    label: 'Server problem: No database backups found',
    messages: ['No database backups found']
  });
});

test('backendWarning counts several problems in its label and lists each', () => {
  const warning = backendWarning({
    ok: false,
    problems: [
      { code: 'backup_stale', message: 'No database backup since 2026-12-05' },
      { code: 'other', message: 'Something else' }
    ]
  });
  assert.equal(warning?.label, '2 server problems');
  assert.deepEqual(warning?.messages, ['No database backup since 2026-12-05', 'Something else']);
});
