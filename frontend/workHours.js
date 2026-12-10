import { norwegianHolidays } from './holidays.js';
import { removeEntriesOnDate } from './tracker.js';

export const WORK_TARGET_HOURS = 7.5;
const MAX_HOURS_PER_DAY = 24;

/**
 * @param {number} value
 * @returns {number}
 */
function roundToTwoDecimals(value) {
  return Math.round(value * 100) / 100;
}

/**
 * @param {number} value
 * @returns {string}
 */
function twoDigits(value) {
  return String(value).padStart(2, '0');
}

/**
 * @param {string} date YYYY-MM-DD
 * @returns {number} 0 (Sunday) to 6 (Saturday), independent of the local timezone
 */
function weekdayOf(date) {
  const [year, month, day] = date.split('-').map(Number);
  return new Date(Date.UTC(year, month - 1, day)).getUTCDay();
}

/**
 * Parses a typed hours value; accepts a decimal comma.
 *
 * @param {string} text
 * @returns {number | null} hours rounded to two decimals, or null when not above 0 and at most 24
 */
export function parseHours(text) {
  const normalised = text.trim().replace(',', '.');
  if (!/^\d+(\.\d+)?$/.test(normalised)) return null;
  const hours = roundToTwoDecimals(Number(normalised));
  return hours > 0 && hours <= MAX_HOURS_PER_DAY ? hours : null;
}

/**
 * @param {string} date YYYY-MM-DD
 * @param {Map<string, string>} [holidays] holidays for the date's year
 * @returns {CalendarKind}
 */
export function calendarKind(date, holidays = norwegianHolidays(Number(date.slice(0, 4)))) {
  if (holidays.has(date)) return 'holiday';
  const weekday = weekdayOf(date);
  return weekday === 0 || weekday === 6 ? 'weekend' : 'workday';
}

/**
 * @param {WorkEvent[]} events
 * @returns {Map<string, WorkEvent>} the event with the latest timestamp for each date
 */
export function latestEntryByDate(events) {
  /** @type {Map<string, WorkEvent>} */
  const latest = new Map();
  for (const event of events) {
    const current = latest.get(event.date);
    if (!current || isNewer(event, current)) latest.set(event.date, event);
  }
  return latest;
}

/**
 * @param {WorkEvent} candidate
 * @param {WorkEvent} current
 * @returns {boolean} whether candidate supersedes current; ties go to the higher id so every device agrees
 */
function isNewer(candidate, current) {
  if (candidate.timestamp !== current.timestamp) return candidate.timestamp > current.timestamp;
  return candidate.id > current.id;
}

/**
 * The timestamp of a work event is when the day was edited; the event's date says which day it is for.
 *
 * @returns {string} ISO instant of now
 */
export function editTimestamp() {
  return Temporal.Now.instant().toString();
}

/**
 * @param {WorkEvent[]} entries
 * @param {WorkEvent} event
 * @returns {{ entries: WorkEvent[], removedIds: string[] }}
 */
export function replaceDay(entries, event) {
  const { kept, removedIds } = removeEntriesOnDate(entries, event.date);
  return { entries: [...kept, event], removedIds };
}

/**
 * Applies what the user chose for one day: log hours, mark the day off, or clear it.
 *
 * @param {WorkEvent[]} entries
 * @param {string} date YYYY-MM-DD
 * @param {DayDecision} decision
 * @param {string} id id for the new event (unused when clearing)
 * @param {string} timestamp ISO timestamp for the new event (unused when clearing)
 * @returns {{ entries: WorkEvent[], removedIds: string[] }}
 */
export function applyDayDecision(entries, date, decision, id, timestamp) {
  if (decision.kind === 'clear') {
    const { kept, removedIds } = removeEntriesOnDate(entries, date);
    return { entries: kept, removedIds };
  }
  const hours = decision.kind === 'worked' ? decision.hours : 0;
  return replaceDay(entries, { id, date, timestamp, kind: decision.kind, hours });
}

/**
 * @param {number} hours
 * @returns {string} at least one and at most two decimals, e.g. 7.0, 7.5, 3.75
 */
export function formatHours(hours) {
  const text = String(roundToTwoDecimals(hours));
  return text.includes('.') ? text : `${text}.0`;
}

/**
 * @param {DayRow} day
 * @param {string} today YYYY-MM-DD
 * @returns {boolean} whether the day adds to the month's target hours
 */
function countsTowardsTarget(day, today) {
  if (day.calendar !== 'workday') return false;
  if (day.entry?.kind === 'vacation' || day.entry?.kind === 'sick') return false;
  if (day.date < today) return true;
  return day.date === today && day.entry?.kind === 'worked';
}

/**
 * @param {WorkEvent[]} events
 * @param {number} year
 * @param {number} month 1 to 12
 * @param {string} today YYYY-MM-DD
 * @returns {MonthSummary}
 */
export function monthSummary(events, year, month, today) {
  const holidays = norwegianHolidays(year);
  const entries = latestEntryByDate(events);
  const daysInMonth = new Date(Date.UTC(year, month, 0)).getUTCDate();
  /** @type {DayRow[]} */
  const days = Array.from({ length: daysInMonth }, (_, index) => {
    const date = `${year}-${twoDigits(month)}-${twoDigits(index + 1)}`;
    return {
      date,
      weekday: weekdayOf(date),
      calendar: calendarKind(date, holidays),
      holidayName: holidays.get(date) ?? null,
      entry: entries.get(date) ?? null,
      isToday: date === today
    };
  });
  const totalHours = roundToTwoDecimals(days.reduce((sum, day) => sum + (day.entry?.hours ?? 0), 0));
  const targetHours = days.filter((day) => countsTowardsTarget(day, today)).length * WORK_TARGET_HOURS;
  const monthHasStarted = days[0].date <= today;
  return {
    days,
    totalHours,
    targetHours,
    balance: monthHasStarted ? roundToTwoDecimals(totalHours - targetHours) : null
  };
}
