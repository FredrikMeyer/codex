// Asthma tab: logging doses by medicine type, the weekly summary, history and chart,
// CSV export, the doctor report, and the edit dialog.
import { lastTypeKey } from './config.js';
import { generateId, createTimestamp, sumForType, migrateToEventLog, weeklyRescueSummary, removeEntriesOnDate } from './tracker.js';
import { buildReportHtml } from './report.js';
import { loadEntries, saveEntries } from './storage.js';
import { todayIso, formatDate } from './dates.js';
import { eventsToCsv } from './csv.js';
import { toast, downloadCsv, renderAsthmaHistory, renderAsthmaChart, renderWeeklySummary } from './ui.js';
import { initAsthmaEditDialog, openAsthmaEditDialog } from './editDialog.js';
import { deleteEventsFromCloud, requestAutoSync } from './syncService.js';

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

const migrationKey = 'asthma-migrated-v2';

/** @returns {UsageEvent[]} */
function loadMigratedEntries() {
  const loaded = loadEntries();
  if (localStorage.getItem(migrationKey)) return loaded;
  const migrated = migrateToEventLog(loaded);
  localStorage.setItem(migrationKey, 'true');
  saveEntries(migrated);
  return migrated;
}

/** @type {MedicineType} */
let selectedMedicineType = /** @type {MedicineType} */ (localStorage.getItem(lastTypeKey) || 'ventoline');
let preventive = false;
let entries = loadMigratedEntries();

/** @returns {UsageEvent[]} */
export function getAsthmaEntries() {
  return entries;
}

/** @param {UsageEvent[]} newEntries @returns {void} */
export function setAsthmaEntries(newEntries) {
  entries = newEntries;
}

/** @param {string} date @returns {void} */
function removeAsthmaDay(date) {
  const { kept, removedIds } = removeEntriesOnDate(entries, date);
  entries = kept;
  saveEntries(entries);
  deleteEventsFromCloud(removedIds);
  renderAsthmaAll(entries);
}

/** @param {UsageEvent[]} events @returns {void} */
export function renderAsthmaAll(events) {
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

/** Clears the counter and redraws, after local data was wiped. @returns {void} */
export function clearAsthmaCount() {
  updateCount(0);
  renderAsthmaAll(entries);
}

/** Moves the date picker to today and shows that day's total. @returns {void} */
export function showAsthmaToday() {
  usageDate.value = todayIso();
  updateCountForCurrentSelection();
}

/** @returns {void} */
export function initAsthmaTab() {
  usageDate.value = todayIso();

  medicineTypeButtons.forEach((btn) => {
    btn.classList.toggle('active', btn.dataset['type'] === selectedMedicineType);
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
    requestAutoSync();
    localStorage.setItem(lastTypeKey, selectedMedicineType);
    updateCount(0);
    renderAsthmaAll(entries);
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

  initAsthmaEditDialog(
    () => entries,
    (updatedEntries) => {
      const date = usageDate.value;
      const previousTotal = sumForType(entries, date, selectedMedicineType);
      const updatedTotal = sumForType(updatedEntries, date, selectedMedicineType);
      entries = updatedEntries;
      if (updatedTotal !== previousTotal) updateCount(updatedTotal);
    },
    renderAsthmaAll
  );
}
