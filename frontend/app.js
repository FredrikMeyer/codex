import { lastTypeKey } from './config.js';
import { generateId, createTimestamp, sumForType, migrateToEventLog, weeklyRescueSummary, parseTabFromSearch, removeEntriesOnDate } from './tracker.js';
import { buildReportHtml } from './report.js';
import { loadEntries, saveEntries, loadWorkEntries, saveWorkEntries } from './storage.js';
import { todayIso, formatDate } from './dates.js';
import { eventsToCsv } from './csv.js';
import { toast, downloadCsv, renderAsthmaHistory, renderAsthmaChart, renderWeeklySummary, renderWorkMonth } from './ui.js';
import { initAsthmaEditDialog, openAsthmaEditDialog } from './editDialog.js';
import { initWorkDialog, openWorkDialog } from './workDialog.js';
import { monthSummary, applyDayDecision, editTimestamp } from './workHours.js';
import { initSyncService, deleteEventsFromCloud, deleteWorkEventsFromCloud } from './syncService.js';
import { initRitalinTab, getRitalinEntries, setRitalinEntries, renderRitalinAll, clearRitalinCount, showRitalinToday } from './ritalinTab.js';

// DOM elements
const usageDate = /** @type {HTMLInputElement} */ (document.getElementById('usage-date'));
const countEl = /** @type {HTMLElement} */ (document.getElementById('count'));
const incBtn = /** @type {HTMLButtonElement} */ (document.getElementById('increment'));
const decBtn = /** @type {HTMLButtonElement} */ (document.getElementById('decrement'));
const saveBtn = /** @type {HTMLButtonElement} */ (document.getElementById('save'));
const resetBtn = /** @type {HTMLButtonElement} */ (document.getElementById('reset-day'));
const exportBtn = /** @type {HTMLButtonElement} */ (document.getElementById('export'));
const doctorReportBtn = /** @type {HTMLButtonElement} */ (document.getElementById('doctor-report'));
const medicineTypeButtons = /** @type {NodeListOf<HTMLButtonElement>} */ (document.querySelectorAll('.medicine-type:not(.edit-asthma-type)'));
const preventiveBtn = /** @type {HTMLButtonElement} */ (document.getElementById('preventive-toggle'));

usageDate.value = todayIso();

/** @type {MedicineType} */
let selectedMedicineType = /** @type {MedicineType} */ (localStorage.getItem(lastTypeKey) || 'ventoline');
let preventive = false;


/** @param {string} date @returns {void} */
function removeAsthmaDay(date) {
  const { kept, removedIds } = removeEntriesOnDate(entries, date);
  entries = kept;
  saveEntries(entries);
  deleteEventsFromCloud(removedIds);
  renderAll(entries);
}

/** @param {UsageEvent[]} events @returns {void} */
function renderAll(events) {
  renderWeeklySummary(weeklyRescueSummary(events));
  renderAsthmaHistory(events, (date) => {
    removeAsthmaDay(date);
    toast('Entry removed');
  }, openAsthmaEditDialog);
  renderAsthmaChart(events);
}

/** @param {number} value @returns {void} */
function updateCount(value) {
  countEl.textContent = String(value);
}

/** @returns {void} */
function updateCountForCurrentSelection() {
  const dateKey = formatDate(usageDate.value);
  updateCount(sumForType(entries, dateKey, selectedMedicineType));
}

/** @returns {void} */
function resetPreventive() {
  preventive = false;
  preventiveBtn.classList.remove('active');
}

let entries = loadEntries();
const migrationKey = 'asthma-migrated-v2';
if (!localStorage.getItem(migrationKey)) {
  entries = migrateToEventLog(entries);
  localStorage.setItem(migrationKey, 'true');
  saveEntries(entries);
}

// Set active medicine type button based on stored preference
medicineTypeButtons.forEach((btn) => {
  if (btn.dataset['type'] === selectedMedicineType) {
    btn.classList.add('active');
  } else {
    btn.classList.remove('active');
  }
});

updateCountForCurrentSelection();

medicineTypeButtons.forEach((btn) => {
  btn.addEventListener('click', () => {
    medicineTypeButtons.forEach((b) => b.classList.remove('active'));
    btn.classList.add('active');
    selectedMedicineType = /** @type {MedicineType} */ (btn.dataset['type'] || 'ventoline');
    resetPreventive();
    updateCountForCurrentSelection();
  });
});

incBtn.addEventListener('click', () => {
  const current = Number(countEl.textContent) || 0;
  updateCount(current + 1);
});

decBtn.addEventListener('click', () => {
  const current = Number(countEl.textContent) || 0;
  updateCount(Math.max(0, current - 1));
});

usageDate.addEventListener('change', () => {
  resetPreventive();
  updateCountForCurrentSelection();
});

preventiveBtn.addEventListener('click', () => {
  preventive = !preventive;
  preventiveBtn.classList.toggle('active', preventive);
});

saveBtn.addEventListener('click', () => {
  const dateKey = formatDate(usageDate.value);
  const newCount = Number(countEl.textContent) || 0;
  if (newCount > 0) {
    entries.push({ id: generateId(), date: dateKey, timestamp: createTimestamp(dateKey), type: selectedMedicineType, count: newCount, preventive });
  }
  saveEntries(entries);
  localStorage.setItem(lastTypeKey, selectedMedicineType);
  updateCount(0);
  renderAll(entries);
  toast('Saved');
});

resetBtn.addEventListener('click', () => {
  removeAsthmaDay(formatDate(usageDate.value));
  updateCount(0);
  toast('Reset for day');
});

exportBtn.addEventListener('click', () => {
  downloadCsv('asthma-usage.csv', eventsToCsv(entries, ['date', 'timestamp', 'type', 'count', 'preventive']));
  toast('CSV exported');
});

doctorReportBtn.addEventListener('click', () => {
  const win = window.open('', '_blank');
  if (!win) return;
  win.document.write(buildReportHtml(entries));
  win.document.close();
});

// --- Tab navigation ---
const tabButtons = document.querySelectorAll('.tab');
const tabPanels = document.querySelectorAll('.tab-panel');

/** @param {string} tabName @returns {void} */
function activateTab(tabName) {
  tabButtons.forEach((b) => {
    const selected = /** @type {HTMLElement} */ (b).dataset['tab'] === tabName;
    b.classList.toggle('active', selected);
    b.setAttribute('aria-selected', String(selected));
  });
  tabPanels.forEach((p) => {
    const selected = /** @type {HTMLElement} */ (p).dataset['panel'] === tabName;
    if (selected) p.removeAttribute('hidden');
    else p.setAttribute('hidden', '');
  });
}

tabButtons.forEach((btn) => {
  btn.addEventListener('click', () => {
    activateTab(/** @type {string} */ (/** @type {HTMLElement} */ (btn).dataset['tab']));
  });
});

const requestedTab = parseTabFromSearch(location.search);
if (requestedTab) activateTab(requestedTab);

initRitalinTab();

let workEntries = loadWorkEntries();

initAsthmaEditDialog(
  () => entries,
  (updatedEntries) => {
    const date = usageDate.value;
    const previousTotal = sumForType(entries, date, selectedMedicineType);
    const updatedTotal = sumForType(updatedEntries, date, selectedMedicineType);
    entries = updatedEntries;
    if (updatedTotal !== previousTotal) updateCount(updatedTotal);
  },
  renderAll
);

// --- Work hours ---
const workMonthEl = /** @type {HTMLElement} */ (document.getElementById('work-month'));
const workMonthLabelEl = /** @type {HTMLElement} */ (document.getElementById('work-month-label'));
const workPrevMonthBtn = /** @type {HTMLButtonElement} */ (document.getElementById('work-prev-month'));
const workNextMonthBtn = /** @type {HTMLButtonElement} */ (document.getElementById('work-next-month'));

let viewedWorkYear = Number(todayIso().slice(0, 4));
let viewedWorkMonth = Number(todayIso().slice(5, 7));
/** @type {MonthSummary | null} */
let workSummary = null;

/** @returns {void} */
function renderWork() {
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

initSyncService({
  getEntries: () => entries,
  setEntries: (e) => { entries = e; },
  getRitalinEntries,
  setRitalinEntries,
  getWorkEntries: () => workEntries,
  setWorkEntries: (e) => { workEntries = e; },
  onSynced: (newEntries) => renderAll(newEntries),
  onRitalinSynced: renderRitalinAll,
  onWorkSynced: renderWork,
  onLocalDataCleared: () => {
    updateCount(0);
    renderAll(entries);
    clearRitalinCount();
    renderWork();
  }
});

const BASE_PATH = '/codex/';

if ('serviceWorker' in navigator) {
  window.addEventListener('load', () => {
    const swUrl = new URL('service-worker.js', new URL(BASE_PATH, window.location.origin));
    navigator.serviceWorker.register(swUrl, { scope: BASE_PATH }).catch(() => {});
  });
}

renderAll(entries);
renderWork();

document.addEventListener('visibilitychange', () => {
  if (document.visibilityState !== 'visible') return;
  const today = todayIso();
  usageDate.value = today;
  updateCountForCurrentSelection();
  showRitalinToday();
  renderWork();
});
