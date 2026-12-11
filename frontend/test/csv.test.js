import { test } from 'node:test';
import assert from 'node:assert/strict';
import { eventsToCsv } from '../csv.js';

const ritalin = (id, date, timestamp, count) => ({ id, date, timestamp, count });

test('eventsToCsv writes only the header for no events', () => {
  assert.equal(eventsToCsv([], ['date', 'timestamp', 'count']), 'date,timestamp,count');
});

test('eventsToCsv orders events by date, then timestamp', () => {
  const events = [
    ritalin('c', '2026-12-02', '2026-12-02T08:00:00Z', 1),
    ritalin('b', '2026-12-01', '2026-12-01T20:00:00Z', 2),
    ritalin('a', '2026-12-01', '2026-12-01T08:00:00Z', 3)
  ];
  assert.equal(
    eventsToCsv(events, ['date', 'timestamp', 'count']),
    [
      'date,timestamp,count',
      '2026-12-01,2026-12-01T08:00:00Z,3',
      '2026-12-01,2026-12-01T20:00:00Z,2',
      '2026-12-02,2026-12-02T08:00:00Z,1'
    ].join('\n')
  );
});

test('eventsToCsv writes the requested columns in the requested order', () => {
  const asthma = { id: 'a', date: '2026-12-01', timestamp: '2026-12-01T08:00:00Z', type: 'spray', count: 2, preventive: true };
  assert.equal(
    eventsToCsv([asthma], ['date', 'timestamp', 'type', 'count', 'preventive']),
    'date,timestamp,type,count,preventive\n2026-12-01,2026-12-01T08:00:00Z,spray,2,true'
  );
});

test('eventsToCsv does not reorder the caller\'s array', () => {
  const events = [ritalin('b', '2026-12-02', 't2', 1), ritalin('a', '2026-12-01', 't1', 1)];
  eventsToCsv(events, ['date']);
  assert.deepEqual(events.map((e) => e.id), ['b', 'a']);
});
