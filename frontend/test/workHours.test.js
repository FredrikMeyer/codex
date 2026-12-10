import { test } from 'node:test';
import assert from 'node:assert/strict';
import { parseHours, calendarKind, latestEntryByDate, replaceDay, applyDayDecision, editTimestamp, monthSummary } from '../workHours.js';

/** @returns {WorkEvent} */
const worked = (date, hours = 7.5, extra = {}) => ({
  id: `id-${date}-${hours}`, date, timestamp: `${date}T17:00:00.000Z`, kind: 'worked', hours, ...extra
});
/** @returns {WorkEvent} */
const off = (date, kind) => ({ id: `id-${date}-${kind}`, date, timestamp: `${date}T07:00:00.000Z`, kind, hours: 0 });

test('parseHours accepts dot and Norwegian decimal comma', () => {
  assert.equal(parseHours('7,5'), 7.5);
  assert.equal(parseHours('7.25'), 7.25);
  assert.equal(parseHours(' 8 '), 8);
});

test('parseHours rounds to two decimals', () => {
  assert.equal(parseHours('7.333'), 7.33);
});

test('parseHours rejects empty, non-numeric, zero, negative and above 24', () => {
  for (const text of ['', 'abc', '0', '-1', '25']) {
    assert.equal(parseHours(text), null, `expected null for "${text}"`);
  }
});

test('parseHours accepts exactly 24', () => {
  assert.equal(parseHours('24'), 24);
});

test('calendarKind distinguishes workdays, weekends and holidays', () => {
  assert.equal(calendarKind('2026-12-07'), 'workday');
  assert.equal(calendarKind('2026-12-05'), 'weekend');
  assert.equal(calendarKind('2026-12-25'), 'holiday');
});

test('calendarKind treats a holiday on a Sunday as a holiday', () => {
  assert.equal(calendarKind('2026-05-17'), 'holiday');
});

test('latestEntryByDate keeps the event with the latest timestamp per date', () => {
  const older = worked('2026-12-01', 4, { id: 'a', timestamp: '2026-12-01T10:00:00.000Z' });
  const newer = worked('2026-12-01', 7.5, { id: 'b', timestamp: '2026-12-01T18:00:00.000Z' });
  assert.equal(latestEntryByDate([newer, older]).get('2026-12-01')?.id, 'b');
  assert.equal(latestEntryByDate([older, newer]).get('2026-12-01')?.id, 'b');
});

test('latestEntryByDate breaks a timestamp tie by id so every device picks the same event', () => {
  const a = worked('2026-12-01', 6, { id: 'a', timestamp: '2026-12-01T12:00:00.000Z' });
  const b = worked('2026-12-01', 8, { id: 'b', timestamp: '2026-12-01T12:00:00.000Z' });
  assert.equal(latestEntryByDate([a, b]).get('2026-12-01')?.id, 'b');
  assert.equal(latestEntryByDate([b, a]).get('2026-12-01')?.id, 'b');
});

test('editTimestamp is the moment of the edit, so a later correction of a past day outranks the original entry', () => {
  const before = Temporal.Now.instant().epochMilliseconds;
  const stamp = Temporal.Instant.from(editTimestamp()).epochMilliseconds;
  assert.ok(stamp >= before && stamp <= Temporal.Now.instant().epochMilliseconds);
  const original = worked('2026-12-01', 4, { id: 'orig', timestamp: '2026-12-01T17:00:00.000Z' });
  const correction = worked('2026-12-01', 7.5, { id: 'fix', timestamp: editTimestamp() });
  assert.equal(latestEntryByDate([original, correction]).get('2026-12-01')?.id, 'fix');
});

test('replaceDay removes every entry on the date and reports their ids', () => {
  const a = worked('2026-12-01', 4, { id: 'a' });
  const b = worked('2026-12-01', 3, { id: 'b' });
  const other = worked('2026-12-02', 7.5, { id: 'c' });
  const replacement = off('2026-12-01', 'vacation');
  const result = replaceDay([a, b, other], replacement);
  assert.deepEqual(result.removedIds, ['a', 'b']);
  assert.deepEqual(result.entries, [other, replacement]);
});

test('applyDayDecision records worked hours as a new event for the date', () => {
  const result = applyDayDecision([], '2026-12-01', { kind: 'worked', hours: 7.5 }, 'n1', '2026-12-01T17:00:00.000Z');
  assert.deepEqual(result.entries, [{ id: 'n1', date: '2026-12-01', timestamp: '2026-12-01T17:00:00.000Z', kind: 'worked', hours: 7.5 }]);
  assert.deepEqual(result.removedIds, []);
});

test('applyDayDecision replaces logged hours with vacation and drops the hours', () => {
  const result = applyDayDecision([worked('2026-12-01', 7.5, { id: 'old' })], '2026-12-01', { kind: 'vacation' }, 'n1', '2026-12-01T17:00:00.000Z');
  assert.deepEqual(result.entries.map((e) => [e.id, e.kind, e.hours]), [['n1', 'vacation', 0]]);
  assert.deepEqual(result.removedIds, ['old']);
});

test('applyDayDecision marks a sick day with zero hours', () => {
  const result = applyDayDecision([], '2026-12-01', { kind: 'sick' }, 'n1', '2026-12-01T17:00:00.000Z');
  assert.deepEqual(result.entries.map((e) => [e.kind, e.hours]), [['sick', 0]]);
});

test('applyDayDecision clear removes every event on the date and reports their ids', () => {
  const other = worked('2026-12-02', 7.5, { id: 'keep' });
  const result = applyDayDecision([worked('2026-12-01', 4, { id: 'a' }), worked('2026-12-01', 3, { id: 'b' }), other], '2026-12-01', { kind: 'clear' }, 'unused', 'unused');
  assert.deepEqual(result.entries, [other]);
  assert.deepEqual(result.removedIds, ['a', 'b']);
});

test('monthSummary treats a cleared day as an empty workday again', () => {
  const cleared = applyDayDecision([off('2026-12-02', 'vacation')], '2026-12-02', { kind: 'clear' }, 'x', 'x').entries;
  const summary = monthSummary(cleared, 2026, 12, '2026-12-03');
  assert.equal(summary.targetHours, 2 * 7.5);
});

const decemberEvents = [
  worked('2026-12-01'), worked('2026-12-02'), worked('2026-12-03'), worked('2026-12-04'),
  worked('2026-12-07'), worked('2026-12-08'), worked('2026-12-09')
];

test('monthSummary balances to zero when every elapsed workday has 7.5 hours and today is empty', () => {
  const summary = monthSummary(decemberEvents, 2026, 12, '2026-12-10');
  assert.equal(summary.totalHours, 52.5);
  assert.equal(summary.targetHours, 52.5);
  assert.equal(summary.balance, 0);
});

test('monthSummary counts today once it has hours', () => {
  const summary = monthSummary([...decemberEvents, worked('2026-12-10')], 2026, 12, '2026-12-10');
  assert.equal(summary.targetHours, 60);
  assert.equal(summary.balance, 0);
});

test('monthSummary counts forgotten earlier workdays as zero hours', () => {
  const summary = monthSummary(decemberEvents.slice(1), 2026, 12, '2026-12-10');
  assert.equal(summary.balance, -7.5);
});

test('monthSummary excludes vacation and sick days from the target', () => {
  const events = [off('2026-12-02', 'vacation'), off('2026-12-03', 'sick'), ...decemberEvents.filter((e) => e.date !== '2026-12-02' && e.date !== '2026-12-03')];
  const summary = monthSummary(events, 2026, 12, '2026-12-10');
  assert.equal(summary.targetHours, 37.5);
  assert.equal(summary.balance, 0);
});

test('monthSummary adds weekend hours to the total without raising the target', () => {
  const summary = monthSummary([...decemberEvents, worked('2026-12-05', 5)], 2026, 12, '2026-12-10');
  assert.equal(summary.totalHours, 57.5);
  assert.equal(summary.targetHours, 52.5);
  assert.equal(summary.balance, 5);
});

test('monthSummary has no balance for a month that starts after today', () => {
  const summary = monthSummary([], 2027, 1, '2026-12-10');
  assert.equal(summary.balance, null);
  assert.equal(summary.days.length, 31);
});

test('monthSummary on the first of the month with nothing logged has a zero balance', () => {
  const summary = monthSummary([], 2026, 12, '2026-12-01');
  assert.equal(summary.targetHours, 0);
  assert.equal(summary.balance, 0);
});

test('monthSummary counts every workday of a past month', () => {
  const summary = monthSummary([], 2026, 11, '2026-12-10');
  assert.equal(summary.targetHours, 21 * 7.5);
  assert.equal(summary.balance, -157.5);
});

test('monthSummary skips holidays when counting the target', () => {
  const summary = monthSummary([], 2026, 12, '2027-01-05');
  assert.equal(summary.targetHours, 22 * 7.5);
});

test('monthSummary uses the latest entry when a date has two', () => {
  const stale = worked('2026-12-01', 3, { id: 'x', timestamp: '2026-12-01T09:00:00.000Z' });
  const summary = monthSummary([stale, ...decemberEvents], 2026, 12, '2026-12-10');
  assert.equal(summary.totalHours, 52.5);
});

test('monthSummary lists one row per day with calendar kind and holiday name', () => {
  const summary = monthSummary([], 2026, 12, '2026-12-10');
  const christmas = summary.days.find((d) => d.date === '2026-12-25');
  assert.equal(christmas?.calendar, 'holiday');
  assert.equal(christmas?.holidayName, 'Christmas Day');
  assert.equal(summary.days[0].date, '2026-12-01');
  assert.equal(summary.days[0].weekday, 2);
  assert.equal(summary.days[4].calendar, 'weekend');
});

test('monthSummary handles a 28-day February', () => {
  assert.equal(monthSummary([], 2027, 2, '2027-03-01').days.length, 28);
});

test('monthSummary marks only the day that is today', () => {
  const todays = monthSummary([], 2026, 12, '2026-12-10').days.filter((day) => day.isToday);
  assert.deepEqual(todays.map((day) => day.date), ['2026-12-10']);
});

test('monthSummary marks no day as today when viewing another month', () => {
  assert.equal(monthSummary([], 2026, 11, '2026-12-10').days.some((day) => day.isToday), false);
  assert.equal(monthSummary([], 2027, 1, '2026-12-10').days.some((day) => day.isToday), false);
});

test('monthSummary marks today even on a weekend or with hours logged', () => {
  const saturday = monthSummary([], 2026, 12, '2026-12-05').days.find((day) => day.isToday);
  assert.equal(saturday?.calendar, 'weekend');
  const logged = monthSummary([worked('2026-12-10')], 2026, 12, '2026-12-10').days.find((day) => day.isToday);
  assert.equal(logged?.entry?.hours, 7.5);
});
