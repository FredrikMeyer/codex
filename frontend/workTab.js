// Work tab: the month view of hours worked, month navigation, and the day dialog.
import { generateId } from './tracker.js';
import { loadWorkEntries, saveWorkEntries } from './storage.js';
import { todayIso } from './dates.js';
import { renderWorkMonth } from './ui.js';
import { initWorkDialog, openWorkDialog } from './workDialog.js';
import { monthSummary, applyDayDecision, editTimestamp } from './workHours.js';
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
  workMonthLabelEl.textContent = new Date(Date.UTC(viewedWorkYear, viewedWorkMonth - 1, 1))
    .toLocaleDateString('en-GB', { month: 'long', year: 'numeric', timeZone: 'UTC' });
}

/** @param {number} deltaMonths @returns {void} */
function stepWorkMonth(deltaMonths) {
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
