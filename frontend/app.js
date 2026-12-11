// App entry point: tab navigation, wiring the tabs to cloud sync, the service worker, and start-up.
import { parseTabFromSearch } from './tracker.js';
import { initSyncService } from './syncService.js';
import { initAsthmaTab, getAsthmaEntries, setAsthmaEntries, renderAsthmaAll, clearAsthmaCount, showAsthmaToday } from './asthmaTab.js';
import { initRitalinTab, getRitalinEntries, setRitalinEntries, renderRitalinAll, clearRitalinCount, showRitalinToday } from './ritalinTab.js';
import { initWorkTab, getWorkEntries, setWorkEntries, renderWork } from './workTab.js';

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

initAsthmaTab();
initRitalinTab();
initWorkTab();

initSyncService({
  getEntries: getAsthmaEntries,
  setEntries: setAsthmaEntries,
  getRitalinEntries,
  setRitalinEntries,
  getWorkEntries,
  setWorkEntries,
  onSynced: renderAsthmaAll,
  onRitalinSynced: renderRitalinAll,
  onWorkSynced: renderWork,
  onLocalDataCleared: () => {
    clearAsthmaCount();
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

renderAsthmaAll(getAsthmaEntries());
renderWork();

document.addEventListener('visibilitychange', () => {
  if (document.visibilityState !== 'visible') return;
  showAsthmaToday();
  showRitalinToday();
  renderWork();
});
