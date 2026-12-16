// App entry point: tab navigation, wiring the tabs to cloud sync, the service worker, and start-up.
import { initNotifications } from './notifications.js';
import { parseTabFromSearch } from './tracker.js';
import { initSyncService } from './syncService.js';
import { initAsthmaTab, getAsthmaEntries, setAsthmaEntries, renderAsthmaAll, clearAsthmaCount, showAsthmaToday } from './asthmaTab.js';
import { initRitalinTab, getRitalinEntries, setRitalinEntries, renderRitalinAll, clearRitalinCount, showRitalinToday } from './ritalinTab.js';
import { initWorkTab, reviewWork, getWorkEntries, setWorkEntries, renderWork } from './workTab.js';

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

// Resolve against the installed app's directory, including /codex/ in production.
const registration = 'serviceWorker' in navigator
  ? navigator.serviceWorker.register(new URL('./service-worker.js', import.meta.url))
    .then(() => navigator.serviceWorker.ready).catch(() => null)
  : Promise.resolve(null);
initNotifications(registration);

renderAsthmaAll(getAsthmaEntries());
renderWork();

document.addEventListener('visibilitychange', () => {
  if (document.visibilityState !== 'visible') return;
  showAsthmaToday();
  showRitalinToday();
  renderWork();
});

/** @param {string} search */
function openReminder(search) {
  const params = new URLSearchParams(search);
  const kind = params.get('review');
  const tab = parseTabFromSearch(search);
  const dialog = document.querySelector('dialog[open]');
  if (dialog) {
    dialog.addEventListener('close', () => openReminder(search), { once: true });
    return;
  }
  if (tab) activateTab(tab);
  if (tab === 'work' && params.has('date')) {
    void reviewWork(params.get('date') || '', kind || 'day');
  } else if (kind === 'report') {
    document.getElementById('doctor-report')?.focus();
  } else if (kind === 'backup') {
    const warning = /** @type {HTMLDetailsElement} */ (document.getElementById('backend-warning'));
    warning.open = true;
    window.scrollTo(0, 0);
  } else if (kind === 'settings') {
    const panel = /** @type {HTMLDetailsElement} */ (document.getElementById('notifications'));
    panel.open = true;
    panel.scrollIntoView();
  }
}

if ('serviceWorker' in navigator) {
  navigator.serviceWorker.addEventListener('message', event => {
    if (event.data?.type === 'notification' && typeof event.data.search === 'string') openReminder(event.data.search);
  });
}
const initial = new URLSearchParams(location.search);
if (initial.has('review') || initial.has('date')) {
  openReminder(location.search);
  initial.delete('date');
  initial.delete('review');
  history.replaceState(null, '', location.pathname + (initial.size ? '?' + initial : '') + location.hash);
}
