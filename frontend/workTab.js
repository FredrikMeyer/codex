// Work tab: the month view of hours worked, month navigation, and the day dialog.
import { generateId } from './tracker.js';
import { apiDownloadWorkEvents } from './api.js';
import { getToken, loadWorkEntries, saveWorkEntries, loadWorkSyncedIds, saveWorkSyncedIds, loadWorkPendingDeletes } from './storage.js';
import { todayIso } from './dates.js';
import { formatBalance, renderWorkMonth } from './ui.js';
import { initWorkDialog, openWorkDialog } from './workDialog.js';
import { WORK_TARGET_HOURS, calendarKind, latestEntryByDate, monthSummary, applyDayDecision, editTimestamp } from './workHours.js';
import { deleteWorkEventsFromCloud } from './syncService.js';

const workMonthEl = /** @type {HTMLElement} */ (document.getElementById('work-month'));
const workMonthLabelEl = /** @type {HTMLElement} */ (document.getElementById('work-month-label'));
const workPrevMonthBtn = /** @type {HTMLButtonElement} */ (document.getElementById('work-prev-month'));
const workNextMonthBtn = /** @type {HTMLButtonElement} */ (document.getElementById('work-next-month'));

let workEntries = loadWorkEntries();
let viewedWorkYear = Number(todayIso().slice(0, 4));
let viewedWorkMonth = Number(todayIso().slice(5, 7));
/** @type {MonthSummary | null} */
let workSummary = null;

/** @returns {WorkEvent[]} */
export function getWorkEntries() {
  return workEntries;
}

/** @param {WorkEvent[]} entries @returns {void} */
export function setWorkEntries(entries) {
  workEntries = entries;
}

/** @returns {void} */
export function renderWork() {
  workSummary = monthSummary(workEntries, viewedWorkYear, viewedWorkMonth, todayIso());
  renderWorkMonth(workSummary);
  renderReview();
  workMonthLabelEl.textContent = new Date(Date.UTC(viewedWorkYear, viewedWorkMonth - 1, 1))
    .toLocaleDateString('en-GB', { month: 'long', year: 'numeric', timeZone: 'UTC' });
}

/** @param {number} deltaMonths @returns {void} */
function stepWorkMonth(deltaMonths) {
  review = null;
  const target = new Date(Date.UTC(viewedWorkYear, viewedWorkMonth - 1 + deltaMonths, 1));
  viewedWorkYear = target.getUTCFullYear();
  viewedWorkMonth = target.getUTCMonth() + 1;
  renderWork();
}

/** @returns {void} */
export function initWorkTab() {
  workPrevMonthBtn.addEventListener('click', () => stepWorkMonth(-1));
  workNextMonthBtn.addEventListener('click', () => stepWorkMonth(1));

  workMonthEl.addEventListener('click', (event) => {
    const row = /** @type {HTMLElement | null} */ (/** @type {Element} */ (event.target).closest('.work-day'));
    const day = workSummary?.days.find((d) => d.date === row?.dataset['date']);
    if (day) openWorkDialog(day);
  });

  initWorkDialog((date, decision) => {
    const result = applyDayDecision(workEntries, date, decision, generateId(), editTimestamp());
    workEntries = result.entries;
    saveWorkEntries(workEntries);
    deleteWorkEventsFromCloud(result.removedIds);
    renderWork();
  });
}

const reviewEl = /** @type {HTMLElement} */ (document.getElementById('work-review'));
/** @type {{dates: string[], note: string, kind: string} | null} */
let review = null;
let lastRequest = 0;

/** @param {string} date */
function selectMonth(date) {
  viewedWorkYear = Number(date.slice(0, 4));
  viewedWorkMonth = Number(date.slice(5, 7));
  renderWork();
}

/** @param {string} date @param {string} note */
function reviewDay(date, note) {
  selectMonth(date);
  const day = workSummary?.days.find(row => row.date === date);
  if (!day) return;
  if (day.entry) {
    const pending = getToken() && !loadWorkSyncedIds().has(day.entry.id);
    note = pending ? 'Saved on this device. Waiting to sync.' :
      day.entry.kind === 'worked' ? 'Hours already logged.' : 'Already marked as a day off.';
  }
  openWorkDialog(day, note);
}

function renderReview() {
  reviewEl.replaceChildren();
  reviewEl.hidden = !review;
  if (!review) return;
  const { dates, note, kind } = review;
  const entries = latestEntryByDate(workEntries);
  const gaps = dates.filter(date => calendarKind(date) === 'workday' && !entries.has(date));
  const label = kind === 'month' ? 'Month' : 'Week';
  const summary = document.createElement('p');
  summary.textContent = (gaps.length ? label + ' · Missing workdays' : label + ' complete') + (note ? ' · ' + note : '');
  if (kind === 'week' && !gaps.length) {
    const balance = dates.reduce((sum, date) => {
      const entry = entries.get(date);
      if (entry?.kind !== 'worked') return sum;
      return sum + entry.hours - (calendarKind(date) === 'workday' ? WORK_TARGET_HOURS : 0);
    }, 0);
    summary.textContent += ' · Balance ' + formatBalance(Math.round(balance * 100) / 100);
  }
  reviewEl.append(summary);
  for (const date of gaps) {
    workMonthEl.querySelector('[data-date="' + date + '"]')?.classList.add('missing');
    const button = document.createElement('button');
    button.type = 'button';
    button.className = 'ghost';
    button.textContent = date;
    button.onclick = () => reviewDay(date, note);
    reviewEl.append(button);
  }
}

/** @param {string} date @param {string} kind */
function reviewDates(date, kind) {
  const end = new Date(date + 'T00:00:00Z');
  const start = new Date(end);
  if (kind === 'week') start.setUTCDate(start.getUTCDate() - (start.getUTCDay() + 6) % 7);
  if (kind === 'month') start.setUTCDate(1);
  const days = [];
  for (; start <= end; start.setUTCDate(start.getUTCDate() + 1)) {
    const iso = start.toISOString().slice(0, 10);
    days.push(iso);
  }
  return days;
}

/** Fetch only for review. Never remove local entries because a server response omitted them.
 * @param {string} date @param {string} kind
 */
export async function reviewWork(date, kind) {
  if (!/^[1-9]\d{3}-\d{2}-\d{2}$/.test(date) || !Number.isFinite(Date.parse(date)) ||
      new Date(date).toISOString().slice(0, 10) !== date || !['day', 'week', 'month'].includes(kind)) return;
  const request = ++lastRequest;
  const dates = reviewDates(date, kind);
  const token = getToken();
  // An already open tab can predate an offline edit made in another window.
  workEntries = loadWorkEntries();
  const original = workEntries;
  const initiallySynced = loadWorkSyncedIds();
  const blocked = loadWorkPendingDeletes();
  let note = '';
  if (token) {
    try {
      const { events } = await apiDownloadWorkEvents(token, AbortSignal.timeout(4000));
      if (request !== lastRequest || getToken() !== token || workEntries !== original) return;
      workEntries = loadWorkEntries();
      const pending = loadWorkPendingDeletes();
      const synced = loadWorkSyncedIds();
      const localIds = new Set(workEntries.map(e => e.id));
      const edits = new Set(workEntries.filter(e => !initiallySynced.has(e.id) || !synced.has(e.id)).map(e => e.date));
      const additions = events.filter(e => dates.includes(e.date) && !edits.has(e.date) &&
        !localIds.has(e.id) && !blocked.has(e.id) && !pending.has(e.id));
      if (additions.length) {
        workEntries = [...workEntries, ...additions];
        saveWorkEntries(workEntries);
        saveWorkSyncedIds(new Set([...synced, ...additions.map(e => e.id)]));
      }
    } catch {
      note = 'Cloud unavailable. Showing local entries.';
    }
  }
  if (request !== lastRequest || getToken() !== token || document.querySelector('dialog[open], [data-panel="work"][hidden]')) return;
  review = kind === 'day' ? null : { dates, kind, note };
  if (kind === 'day') reviewDay(date, note);
  else {
    selectMonth(date);
    reviewEl.scrollIntoView({ block: 'center' });
  }
}
