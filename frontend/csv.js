// Pure CSV building for event exports.

/**
 * One header row, then the events ordered by date and timestamp.
 *
 * @template {UsageEvent | RitalinEvent} T
 * @param {T[]} events
 * @param {(keyof T & string)[]} columns
 * @returns {string}
 */
export function eventsToCsv(events, columns) {
  const sorted = [...events].sort((a, b) => a.date.localeCompare(b.date) || a.timestamp.localeCompare(b.timestamp));
  const rows = [columns, ...sorted.map((event) => columns.map((column) => event[column]))];
  return rows.map((row) => row.join(',')).join('\n');
}
