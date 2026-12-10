import { test } from 'node:test';
import assert from 'node:assert/strict';
import { buildWeeklySummaryHtml, buildWorkMonthHtml } from '../ui.js';
import { monthSummary } from '../workHours.js';

test('buildWeeklySummaryHtml shows no-use message when both weeks are zero', () => {
  const html = buildWeeklySummaryHtml({ thisWeek: 0, lastWeek: 0, delta: 0 });
  assert.ok(html.includes('weekly-none'));
  assert.ok(html.includes('No rescue uses in the last 2 weeks'));
});

test('buildWeeklySummaryHtml shows singular "use" when thisWeek is 1', () => {
  const html = buildWeeklySummaryHtml({ thisWeek: 1, lastWeek: 0, delta: 1 });
  assert.ok(html.includes('1 rescue use this week'));
});

test('buildWeeklySummaryHtml shows plural "uses" when thisWeek is not 1', () => {
  const html = buildWeeklySummaryHtml({ thisWeek: 3, lastWeek: 0, delta: 3 });
  assert.ok(html.includes('3 rescue uses this week'));
});

test('buildWeeklySummaryHtml shows better class and down arrow when delta is negative', () => {
  const html = buildWeeklySummaryHtml({ thisWeek: 1, lastWeek: 3, delta: -2 });
  assert.ok(html.includes('class="weekly-delta better"'));
  assert.ok(html.includes('↓2 from last week'));
});

test('buildWeeklySummaryHtml shows worse class and up arrow when delta is positive', () => {
  const html = buildWeeklySummaryHtml({ thisWeek: 4, lastWeek: 2, delta: 2 });
  assert.ok(html.includes('class="weekly-delta worse"'));
  assert.ok(html.includes('↑2 from last week'));
});

test('buildWeeklySummaryHtml shows same class and neutral text when delta is zero and usage exists', () => {
  const html = buildWeeklySummaryHtml({ thisWeek: 2, lastWeek: 2, delta: 0 });
  assert.ok(html.includes('class="weekly-delta same"'));
  assert.ok(html.includes('same as last week'));
});

/** @returns {WorkEvent} */
const workEvent = (date, kind, hours) => ({ id: `id-${date}`, date, timestamp: `${date}T17:00:00.000Z`, kind, hours });
const rowFor = (html, date) => html.split('<button').find((chunk) => chunk.includes(`data-date="${date}"`)) ?? '';

test('buildWorkMonthHtml renders one tappable row per day with logged hours', () => {
  const html = buildWorkMonthHtml(monthSummary([workEvent('2026-12-01', 'worked', 7.5)], 2026, 12, '2026-12-02'));
  assert.equal(html.split('data-date=').length - 1, 31);
  assert.ok(rowFor(html, '2026-12-01').includes('7.5 h'));
});

test('buildWorkMonthHtml names the holiday on a public holiday row', () => {
  const html = buildWorkMonthHtml(monthSummary([], 2026, 12, '2026-12-02'));
  assert.ok(rowFor(html, '2026-12-25').includes('Holiday: Christmas Day'));
});

test('buildWorkMonthHtml labels vacation and sick days', () => {
  const html = buildWorkMonthHtml(monthSummary([workEvent('2026-12-01', 'vacation', 0), workEvent('2026-12-02', 'sick', 0)], 2026, 12, '2026-12-03'));
  assert.ok(rowFor(html, '2026-12-01').includes('Vacation'));
  assert.ok(rowFor(html, '2026-12-02').includes('Sick'));
});

test('buildWorkMonthHtml shows both the weekend label and hours logged on a Saturday', () => {
  const html = buildWorkMonthHtml(monthSummary([workEvent('2026-12-05', 'worked', 5)], 2026, 12, '2026-12-07'));
  const row = rowFor(html, '2026-12-05');
  assert.ok(row.includes('Weekend'));
  assert.ok(row.includes('5.0 h'));
});

test('buildWorkMonthHtml leaves an empty workday without hours or label', () => {
  const html = buildWorkMonthHtml(monthSummary([], 2026, 12, '2026-12-02'));
  const row = rowFor(html, '2026-12-03');
  assert.ok(!row.includes(' h<'));
  assert.ok(!row.includes('Weekend'));
});

test('buildWorkMonthHtml shows a positive balance with a plus sign', () => {
  const events = [workEvent('2026-12-01', 'worked', 10)];
  const html = buildWorkMonthHtml(monthSummary(events, 2026, 12, '2026-12-02'));
  assert.ok(html.includes('class="work-balance positive"'));
  assert.ok(html.includes('+2.5 h'));
});

test('buildWorkMonthHtml shows a negative balance with a minus sign', () => {
  const events = [workEvent('2026-12-01', 'worked', 6.5)];
  const html = buildWorkMonthHtml(monthSummary(events, 2026, 12, '2026-12-02'));
  assert.ok(html.includes('class="work-balance negative"'));
  assert.ok(html.includes('−1.0 h'));
});

test('buildWorkMonthHtml shows an even balance as zero', () => {
  const html = buildWorkMonthHtml(monthSummary([workEvent('2026-12-01', 'worked', 7.5)], 2026, 12, '2026-12-02'));
  assert.ok(html.includes('class="work-balance even"'));
  assert.ok(html.includes('0.0 h'));
});

test('buildWorkMonthHtml omits the balance for a month that has not started', () => {
  const html = buildWorkMonthHtml(monthSummary([], 2027, 1, '2026-12-10'));
  assert.ok(!html.includes('work-balance'));
});

test('buildWorkMonthHtml shows total and target hours with two-decimal precision when needed', () => {
  const html = buildWorkMonthHtml(monthSummary([workEvent('2026-12-01', 'worked', 3.75)], 2026, 12, '2026-12-02'));
  assert.ok(html.includes('3.75 h'));
  assert.ok(html.includes('7.5 h target'));
});

test('buildWorkMonthHtml highlights only today and exposes it to assistive technology', () => {
  const html = buildWorkMonthHtml(monthSummary([], 2026, 12, '2026-12-10'));
  assert.ok(rowFor(html, '2026-12-10').includes('class="work-day workday today"'));
  assert.ok(rowFor(html, '2026-12-10').includes('aria-current="date"'));
  assert.equal(html.split('today').length - 1, 1);
  assert.equal(html.split('aria-current').length - 1, 1);
});

test('buildWorkMonthHtml keeps the weekend styling when today is a Saturday', () => {
  const html = buildWorkMonthHtml(monthSummary([], 2026, 12, '2026-12-05'));
  assert.ok(rowFor(html, '2026-12-05').includes('class="work-day weekend today"'));
});

test('buildWorkMonthHtml highlights nothing when the viewed month does not contain today', () => {
  const html = buildWorkMonthHtml(monthSummary([], 2026, 11, '2026-12-10'));
  assert.equal(html.includes('today'), false);
  assert.equal(html.includes('aria-current'), false);
});
