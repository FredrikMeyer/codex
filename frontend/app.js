import { lastTypeKey } from './config.js';
import { generateId, createTimestamp, sumForType, migrateToEventLog, weeklyRescueSummary, parseTabFromSearch, removeEntriesOnDate } from './tracker.js';
import { buildReportHtml } from './report.js';
import { loadEntries, saveEntries, loadRitalinEntries, saveRitalinEntries, loadWorkEntries, saveWorkEntries } from './storage.js';
import { toast, renderAsthmaHistory, renderAsthmaChart, renderRitalinHistory, renderRitalinChart, renderWeeklySummary, renderWorkMonth } from './ui.js';
import { initAsthmaEditDialog, openAsthmaEditDialog, initRitalinEditDialog, openRitalinEditDialog } from './editDialog.js';
import { initWorkDialog, openWorkDialog } from './workDialog.js';
import { monthSummary, applyDayDecision, editTimestamp } from './workHours.js';
import { initSyncService, deleteEventsFromCloud, deleteRitalinEventsFromCloud, deleteWorkEventsFromCloud } from './syncService.js';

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

usageDate.value = typeof Temporal !== 'undefined'
  ? Temporal.Now.plainDateISO().toString()
  : new Date().toISOString().slice(0, 10);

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

/** @param {string} value @returns {string} */
function formatDate(value) {
  return Temporal.PlainDate.from(value).toString();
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
  const sorted = [...entries].sort((a, b) => a.date.localeCompare(b.date) || a.timestamp.localeCompare(b.timestamp));
  const rows = [
    ['date', 'timestamp', 'type', 'count', 'preventive'],
    ...sorted.map((e) => [e.date, e.timestamp, e.type, e.count, e.preventive])
  ];
  const csv = rows.map((r) => r.join(',')).join('\n');
  const blob = new Blob([csv], { type: 'text/csv' });
  const url = URL.createObjectURL(blob);
  const a = document.createElement('a');
  a.href = url;
  a.download = 'asthma-usage.csv';
  a.click();
  URL.revokeObjectURL(url);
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

/** @param {string} date @returns {void} */
function removeRitalinDay(date) {
  const { kept, removedIds } = removeEntriesOnDate(ritalinEntries, date);
  ritalinEntries = kept;
  saveRitalinEntries(ritalinEntries);
  deleteRitalinEventsFromCloud(removedIds);
  renderRitalinAll(ritalinEntries);
}

/** @param {RitalinEvent[]} events @returns {void} */
function renderRitalinAll(events) {
  renderRitalinHistory(events, (date) => {
    removeRitalinDay(date);
    toast('Entry removed');
  }, openRitalinEditDialog);
  renderRitalinChart(events);
}

// --- Ritalin DOM elements ---
const ritalinDateEl = /** @type {HTMLInputElement} */ (document.getElementById('ritalin-date'));
const ritalinCountEl = /** @type {HTMLElement} */ (document.getElementById('ritalin-count'));
const ritalinIncBtn = /** @type {HTMLButtonElement} */ (document.getElementById('ritalin-increment'));
const ritalinDecBtn = /** @type {HTMLButtonElement} */ (document.getElementById('ritalin-decrement'));
const ritalinSaveBtn = /** @type {HTMLButtonElement} */ (document.getElementById('ritalin-save'));
const ritalinResetBtn = /** @type {HTMLButtonElement} */ (document.getElementById('ritalin-reset-day'));
const ritalinExportBtn = /** @type {HTMLButtonElement} */ (document.getElementById('ritalin-export'));

ritalinDateEl.value = typeof Temporal !== 'undefined'
  ? Temporal.Now.plainDateISO().toString()
  : new Date().toISOString().slice(0, 10);

let ritalinEntries = loadRitalinEntries();
let workEntries = loadWorkEntries();

/**
 * @param {RitalinEvent[]} events
 * @param {string} date
 */
function sumRitalinForDate(events, date) {
  return events.filter((e) => e.date === date).reduce((sum, e) => sum + e.count, 0);
}

/** @returns {void} */
function updateRitalinCountForDate() {
  const date = formatDate(ritalinDateEl.value);
  ritalinCountEl.textContent = String(sumRitalinForDate(ritalinEntries, date));
}

ritalinDateEl.addEventListener('change', updateRitalinCountForDate);

ritalinIncBtn.addEventListener('click', () => {
  ritalinCountEl.textContent = String((Number(ritalinCountEl.textContent) || 0) + 1);
});

ritalinDecBtn.addEventListener('click', () => {
  ritalinCountEl.textContent = String(Math.max(0, (Number(ritalinCountEl.textContent) || 0) - 1));
});

ritalinSaveBtn.addEventListener('click', () => {
  const dateKey = formatDate(ritalinDateEl.value);
  const newCount = Number(ritalinCountEl.textContent) || 0;
  if (newCount > 0) {
    ritalinEntries.push({ id: generateId(), date: dateKey, timestamp: createTimestamp(dateKey), count: newCount });
  }
  saveRitalinEntries(ritalinEntries);
  ritalinCountEl.textContent = '0';
  renderRitalinAll(ritalinEntries);
  toast('Saved');
});

ritalinResetBtn.addEventListener('click', () => {
  removeRitalinDay(formatDate(ritalinDateEl.value));
  ritalinCountEl.textContent = '0';
  toast('Reset for day');
});

ritalinExportBtn.addEventListener('click', () => {
  const sorted = [...ritalinEntries].sort((a, b) => a.date.localeCompare(b.date) || a.timestamp.localeCompare(b.timestamp));
  const rows = [
    ['date', 'timestamp', 'count'],
    ...sorted.map((e) => [e.date, e.timestamp, e.count])
  ];
  const csv = rows.map((r) => r.join(',')).join('\n');
  const blob = new Blob([csv], { type: 'text/csv' });
  const url = URL.createObjectURL(blob);
  const a = document.createElement('a');
  a.href = url;
  a.download = 'ritalin-usage.csv';
  a.click();
  URL.revokeObjectURL(url);
  toast('CSV exported');
});

updateRitalinCountForDate();
renderRitalinAll(ritalinEntries);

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

initRitalinEditDialog(
  () => ritalinEntries,
  (updatedEntries) => {
    const date = ritalinDateEl.value;
    const previousTotal = sumRitalinForDate(ritalinEntries, date);
    const updatedTotal = sumRitalinForDate(updatedEntries, date);
    ritalinEntries = updatedEntries;
    if (updatedTotal !== previousTotal) ritalinCountEl.textContent = String(updatedTotal);
  },
  renderRitalinAll
);

// --- Work hours ---
const workMonthEl = /** @type {HTMLElement} */ (document.getElementById('work-month'));
const workMonthLabelEl = /** @type {HTMLElement} */ (document.getElementById('work-month-label'));
const workPrevMonthBtn = /** @type {HTMLButtonElement} */ (document.getElementById('work-prev-month'));
const workNextMonthBtn = /** @type {HTMLButtonElement} */ (document.getElementById('work-next-month'));

/** @returns {string} */
function todayIso() {
  return typeof Temporal !== 'undefined'
    ? Temporal.Now.plainDateISO().toString()
    : new Date().toISOString().slice(0, 10);
}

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
  getRitalinEntries: () => ritalinEntries,
  setRitalinEntries: (e) => { ritalinEntries = e; },
  getWorkEntries: () => workEntries,
  setWorkEntries: (e) => { workEntries = e; },
  onSynced: (newEntries) => renderAll(newEntries),
  onRitalinSynced: (newEntries) => renderRitalinAll(newEntries),
  onWorkSynced: renderWork,
  onLocalDataCleared: () => {
    updateCount(0);
    renderAll(entries);
    ritalinCountEl.textContent = '0';
    renderRitalinAll(ritalinEntries);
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
  const today = typeof Temporal !== 'undefined'
    ? Temporal.Now.plainDateISO().toString()
    : new Date().toISOString().slice(0, 10);
  usageDate.value = today;
  updateCountForCurrentSelection();
  ritalinDateEl.value = today;
  updateRitalinCountForDate();
  renderWork();
});
