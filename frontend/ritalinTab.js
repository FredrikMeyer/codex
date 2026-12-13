// Ritalin tab: logging doses for a day, the history and chart, CSV export, and the edit dialog.
import { generateId, createTimestamp, removeEntriesOnDate } from './tracker.js';
import { loadRitalinEntries, saveRitalinEntries } from './storage.js';
import { todayIso, formatDate } from './dates.js';
import { eventsToCsv } from './csv.js';
import { toast, downloadCsv, renderRitalinHistory, renderRitalinChart } from './ui.js';
import { initRitalinEditDialog, openRitalinEditDialog } from './editDialog.js';
import { deleteRitalinEventsFromCloud, requestAutoSync } from './syncService.js';

const ritalinDateEl = /** @type {HTMLInputElement} */ (document.getElementById('ritalin-date'));
const ritalinCountEl = /** @type {HTMLElement} */ (document.getElementById('ritalin-count'));
const ritalinIncBtn = /** @type {HTMLButtonElement} */ (document.getElementById('ritalin-increment'));
const ritalinDecBtn = /** @type {HTMLButtonElement} */ (document.getElementById('ritalin-decrement'));
const ritalinSaveBtn = /** @type {HTMLButtonElement} */ (document.getElementById('ritalin-save'));
const ritalinResetBtn = /** @type {HTMLButtonElement} */ (document.getElementById('ritalin-reset-day'));
const ritalinExportBtn = /** @type {HTMLButtonElement} */ (document.getElementById('ritalin-export'));

let ritalinEntries = loadRitalinEntries();

/** @returns {RitalinEvent[]} */
export function getRitalinEntries() {
  return ritalinEntries;
}

/** @param {RitalinEvent[]} entries @returns {void} */
export function setRitalinEntries(entries) {
  ritalinEntries = entries;
}

/** @param {string} date @returns {void} */
function removeRitalinDay(date) {
  const { kept, removedIds } = removeEntriesOnDate(ritalinEntries, date);
  ritalinEntries = kept;
  saveRitalinEntries(ritalinEntries);
  deleteRitalinEventsFromCloud(removedIds);
  renderRitalinAll(ritalinEntries);
}

/** @param {RitalinEvent[]} events @returns {void} */
export function renderRitalinAll(events) {
  renderRitalinHistory(events, (date) => {
    removeRitalinDay(date);
    toast('Entry removed');
  }, openRitalinEditDialog);
  renderRitalinChart(events);
}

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

/** Clears the counter and redraws, after local data was wiped. @returns {void} */
export function clearRitalinCount() {
  ritalinCountEl.textContent = '0';
  renderRitalinAll(ritalinEntries);
}

/** Moves the date picker to today and shows that day's total. @returns {void} */
export function showRitalinToday() {
  ritalinDateEl.value = todayIso();
  updateRitalinCountForDate();
}

/** @returns {void} */
export function initRitalinTab() {
  ritalinDateEl.value = todayIso();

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
    requestAutoSync();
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
    downloadCsv('ritalin-usage.csv', eventsToCsv(ritalinEntries, ['date', 'timestamp', 'count']));
    toast('CSV exported');
  });

  updateRitalinCountForDate();
  renderRitalinAll(ritalinEntries);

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
}
