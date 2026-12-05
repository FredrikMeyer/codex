import { test } from 'node:test';
import assert from 'node:assert/strict';
import { norwegianHolidays } from '../holidays.js';

test('norwegianHolidays has the twelve official public holidays', () => {
  assert.equal(norwegianHolidays(2026).size, 12);
});

test('norwegianHolidays 2026 derives moveable holidays from Easter on 5 April', () => {
  const holidays = norwegianHolidays(2026);
  assert.equal(holidays.get('2026-04-02'), 'Maundy Thursday');
  assert.equal(holidays.get('2026-04-03'), 'Good Friday');
  assert.equal(holidays.get('2026-04-05'), 'Easter Sunday');
  assert.equal(holidays.get('2026-04-06'), 'Easter Monday');
  assert.equal(holidays.get('2026-05-14'), 'Ascension Day');
  assert.equal(holidays.get('2026-05-24'), 'Whit Sunday');
  assert.equal(holidays.get('2026-05-25'), 'Whit Monday');
});

test('norwegianHolidays 2025 derives moveable holidays from Easter on 20 April', () => {
  const holidays = norwegianHolidays(2025);
  assert.ok(holidays.has('2025-04-17'));
  assert.ok(holidays.has('2025-04-18'));
  assert.ok(holidays.has('2025-04-20'));
  assert.ok(holidays.has('2025-04-21'));
});

test('norwegianHolidays includes fixed holidays even when they fall on a Sunday', () => {
  const holidays = norwegianHolidays(2026);
  assert.equal(holidays.get('2026-01-01'), 'New Year\'s Day');
  assert.equal(holidays.get('2026-05-01'), 'Labour Day');
  assert.equal(holidays.get('2026-05-17'), 'Constitution Day');
  assert.equal(holidays.get('2026-12-25'), 'Christmas Day');
  assert.equal(holidays.get('2026-12-26'), 'Boxing Day');
});

test('norwegianHolidays does not treat 24 and 31 December as holidays', () => {
  const holidays = norwegianHolidays(2026);
  assert.ok(!holidays.has('2026-12-24'));
  assert.ok(!holidays.has('2026-12-31'));
});
