import { makeEventKind, pendingUploads, hasNothingToUpload, uploadPending, downloadAll, flushAllDeletes } from './syncActions.js';
import { createSerialQueue } from './syncQueue.js';
import { saveEntries, saveRitalinEntries, saveWorkEntries, getToken, setToken, clearToken, hasToken, loadAsthmaSyncedIds, saveAsthmaSyncedIds, loadAsthmaPendingDeletes, saveAsthmaPendingDeletes, loadRitalinPendingDeletes, saveRitalinPendingDeletes, loadWorkPendingDeletes, saveWorkPendingDeletes, loadRitalinSyncedIds, saveRitalinSyncedIds, loadWorkSyncedIds, saveWorkSyncedIds } from './storage.js';
import { apiGenerateCode, apiGenerateToken, apiFetchCode, apiUploadEvents, apiDownloadEvents, apiUploadRitalinEvents, apiDownloadRitalinEvents, apiDeleteEvents, apiDeleteRitalinEvents, apiUploadWorkEvents, apiDownloadWorkEvents, apiDeleteWorkEvents, apiFetchStatus } from './api.js';
import { toast, updateSyncStatus as renderSyncStatus, renderBackendWarning } from './ui.js';
import { backendWarning } from './backendStatus.js';
import { codeSignInEnabled } from './passkeys.js';
import { initRecoveryUi } from './recoveryUi.js';
import { initPasskeysUi } from './passkeysUi.js';

/** @typedef {import('./syncActions.js').EventKind} EventKind */
/** @template {UsageEvent | RitalinEvent | WorkEvent} T @typedef {import('./syncActions.js').EventKindSpec<T>} EventKindSpec */

// DOM elements
const syncStatusText = document.getElementById('sync-status-text');
const syncStatusDot = document.querySelector('.status-dot');
const syncSetupSection = document.getElementById('sync-setup');
const syncConfiguredSection = document.getElementById('sync-configured');
const generateCodeBtn = /** @type {HTMLButtonElement} */ (document.getElementById('generate-code'));
const generatedCodeDisplay = /** @type {HTMLElement} */ (document.getElementById('generated-code'));
const codeInput = /** @type {HTMLInputElement} */ (document.getElementById('code-input'));
const completeSetupBtn = /** @type {HTMLButtonElement} */ (document.getElementById('complete-setup'));
const disconnectBtn = /** @type {HTMLButtonElement} */ (document.getElementById('disconnect-sync'));
const clearLocalDataBtn = /** @type {HTMLButtonElement} */ (document.getElementById('clear-local-data'));
const tokenInput = /** @type {HTMLInputElement} */ (document.getElementById('token-input'));
const enterTokenBtn = /** @type {HTMLButtonElement} */ (document.getElementById('enter-token'));
const showCodeBtn = /** @type {HTMLButtonElement} */ (document.getElementById('show-code'));
const syncFromCloudBtn = /** @type {HTMLButtonElement} */ (document.getElementById('sync-from-cloud'));
const syncToCloudBtn = /** @type {HTMLButtonElement} */ (document.getElementById('sync-to-cloud'));
const syncCollapses = /** @type {NodeListOf<HTMLDetailsElement>} */ (document.querySelectorAll('.sync-collapse'));
if (syncCollapses.length > 0) {
  const mobile = window.matchMedia('(max-width: 600px)');
  const applyCollapse = () => { syncCollapses.forEach(d => { d.open = !mobile.matches; }); };
  applyCollapse();
  mobile.addEventListener('change', applyCollapse);
}

/** @type {{ asthma: EventKindSpec<UsageEvent>, ritalin: EventKindSpec<RitalinEvent>, work: EventKindSpec<WorkEvent> }} */
const eventKindSpecs = {
  asthma: {
    name: 'asthma',
    saveEntries,
    loadSyncedIds: loadAsthmaSyncedIds,
    saveSyncedIds: saveAsthmaSyncedIds,
    apiUpload: apiUploadEvents,
    apiDownload: apiDownloadEvents,
    apiDelete: apiDeleteEvents,
    loadPendingDeletes: loadAsthmaPendingDeletes,
    savePendingDeletes: saveAsthmaPendingDeletes
  },
  ritalin: {
    name: 'ritalin',
    saveEntries: saveRitalinEntries,
    loadSyncedIds: loadRitalinSyncedIds,
    saveSyncedIds: saveRitalinSyncedIds,
    apiUpload: apiUploadRitalinEvents,
    apiDownload: apiDownloadRitalinEvents,
    apiDelete: apiDeleteRitalinEvents,
    loadPendingDeletes: loadRitalinPendingDeletes,
    savePendingDeletes: saveRitalinPendingDeletes
  },
  work: {
    name: 'work',
    saveEntries: saveWorkEntries,
    loadSyncedIds: loadWorkSyncedIds,
    saveSyncedIds: saveWorkSyncedIds,
    apiUpload: apiUploadWorkEvents,
    apiDownload: apiDownloadWorkEvents,
    apiDelete: apiDeleteWorkEvents,
    loadPendingDeletes: loadWorkPendingDeletes,
    savePendingDeletes: saveWorkPendingDeletes
  }
};

/** @type {EventKind[]} */
let eventKinds = [];
/** @type {(() => void) | undefined} */
let _onLocalDataCleared;
/** @type {{ resetForCurrentToken: () => void }} */
let recoveryUi = { resetForCurrentToken() {} };
/** @type {{ reset: () => void }} */
let passkeysUi = { reset() {} };
/** @returns {Promise<void>} */
async function refreshBackendStatus() {
  const token = getToken();
  if (!token) {
    renderBackendWarning(null);
    return;
  }
  /** @type {BackendWarning | null} */
  let warning = null;
  try {
    warning = backendWarning(await apiFetchStatus(token));
  } catch {
    // Being offline or signed out is reported by the sync status; show no server warning.
  }
  if (getToken() === token) renderBackendWarning(warning);
}

/** @returns {void} */
function updateSyncStatus() {
  void refreshBackendStatus();
  recoveryUi.resetForCurrentToken();
  passkeysUi.reset();
  renderSyncStatus(hasToken(), {
    syncStatusText, syncStatusDot, syncSetupSection, syncConfiguredSection,
    syncFromCloudBtn, syncToCloudBtn
  });
}

/** @returns {void} */
function showSessionExpired() {
  renderSyncStatus(false, {
    syncStatusText, syncStatusDot, syncSetupSection, syncConfiguredSection,
    syncFromCloudBtn, syncToCloudBtn
  });
  if (syncStatusText) syncStatusText.textContent = 'Session expired — reconnect';
}

/** @returns {Promise<void>} */
async function checkLoginOnStartup() {
  const token = getToken();
  if (!token) return;
  if (syncStatusText) syncStatusText.textContent = 'Checking connection...';
  try {
    await apiFetchCode(token);
    if (getToken() === token) updateSyncStatus();
  } catch (error) {
    // A slow response must not overwrite a newer sign-in or disconnect.
    if (getToken() !== token) return;
    if (/** @type {{status?: number}} */ (error)?.status === 401) {
      showSessionExpired();
    } else if (syncStatusText) {
      syncStatusText.textContent = 'Connection unavailable';
      if (syncStatusDot) syncStatusDot.classList.remove('connected');
    }
  }
}

/** @returns {Promise<void>} */
async function generateCode() {
  try {
    generateCodeBtn.disabled = true;
    generateCodeBtn.textContent = 'Generating...';

    const data = await apiGenerateCode();
    generatedCodeDisplay.textContent = data.code;
    generatedCodeDisplay.classList.add('show');
    toast('Code generated! Enter it below to complete setup.');
  } catch (error) {
    toast('Failed to generate code. Check your connection.');
    console.error('Generate code error:', error);
  } finally {
    generateCodeBtn.disabled = false;
    generateCodeBtn.textContent = 'Generate Code';
  }
}

/** @returns {Promise<void>} */
async function completeSetup() {
  const code = codeInput.value.trim().toUpperCase();
  if (!code) {
    toast('Please enter a code');
    return;
  }

  if (code.length !== 6) {
    toast('Code must be 6 characters');
    return;
  }

  try {
    completeSetupBtn.disabled = true;
    completeSetupBtn.textContent = 'Connecting...';

    const data = await apiGenerateToken(code);
    setToken(data.token);

    codeInput.value = '';
    generatedCodeDisplay.textContent = '';
    generatedCodeDisplay.classList.remove('show');

    updateSyncStatus();
    toast('Cloud sync connected!');
  } catch (error) {
    toast(/** @type {Error} */ (error).message || 'Failed to connect. Please try again.');
    console.error('Complete setup error:', error);
  } finally {
    completeSetupBtn.disabled = false;
    completeSetupBtn.textContent = 'Complete Setup';
  }
}

/** @returns {void} */
function clearLocalData() {
  if (confirm('Clear all local data on this device? Your cloud data is unaffected. You can sync it back afterwards.')) {
    eventKinds.forEach((kind) => kind.clearLocal());
    if (_onLocalDataCleared) _onLocalDataCleared();
    toast('Local data cleared');
  }
}

/** @returns {void} */
function disconnectSync() {
  if (confirm('Are you sure you want to disconnect cloud sync? Your local data will remain safe.')) {
    clearToken();
    updateSyncStatus();
    toast('Cloud sync disconnected');
  }
}

/** @returns {Promise<void>} */
async function showCode() {
  const token = getToken();
  if (!token) {
    toast('Please set up cloud sync first');
    return;
  }

  try {
    if (!await codeSignInEnabled(token)) {
      toast('Code sign-in is disabled. Use a passkey or recovery code.');
      return;
    }
    const data = await apiFetchCode(token);
    const code = data.code;

    if (navigator.clipboard) {
      try {
        await navigator.clipboard.writeText(code);
        toast(`Your code: ${code} (copied to clipboard!)`);
      } catch (_) {
        toast(`Your code: ${code}`);
      }
    } else {
      toast(`Your code: ${code}`);
    }
  } catch (error) {
    if (/** @type {any} */ (error).status === 401) {
      toast('Session expired. Please reconnect.');
      clearToken();
      updateSyncStatus();
      return;
    }
    toast('Failed to retrieve code. Check your connection.');
    console.error('Show code error:', error);
  }
}

/** @returns {Promise<void>} */
const syncToCloud = () => enqueueSync(runSyncToCloud);

/** @returns {Promise<void>} */
async function runSyncToCloud() {
  const token = getToken();
  if (!token) {
    toast('Please set up cloud sync first');
    return;
  }

  await flushAllDeletes(eventKinds, token);
  const pending = pendingUploads(eventKinds);

  if (hasNothingToUpload(pending)) {
    toast('Nothing new to sync');
    return;
  }

  try {
    syncToCloudBtn.disabled = true;
    syncToCloudBtn.textContent = 'Syncing...';

    const { message } = await uploadPending(eventKinds, pending, token);
    toast(message);
  } catch (error) {
    toast('Sync failed. Check your connection.');
    console.error('Sync error:', error);
  } finally {
    syncToCloudBtn.disabled = false;
    syncToCloudBtn.textContent = 'Sync to Cloud';
    void refreshBackendStatus();
  }
}

/** @returns {Promise<void>} */
const syncFromCloud = () => enqueueSync(runSyncFromCloud);

/** @returns {Promise<void>} */
async function runSyncFromCloud() {
  const token = getToken();
  if (!token) {
    toast('Please set up cloud sync first');
    return;
  }

  try {
    syncFromCloudBtn.disabled = true;
    syncFromCloudBtn.textContent = 'Syncing...';

    await flushAllDeletes(eventKinds, token);
    toast(await downloadAll(eventKinds, token));
  } catch (error) {
    toast(/** @type {Error} */ (error).message || 'Sync failed. Check your connection.');
    console.error('Sync from cloud error:', error);
  } finally {
    syncFromCloudBtn.disabled = false;
    syncFromCloudBtn.textContent = 'Sync from Cloud';
    void refreshBackendStatus();
  }
}

/**
 * @param {EventKindSpec<any>} spec
 * @param {string[]} ids
 * @returns {Promise<void>}
 */
async function deleteFromCloud(spec, ids) {
  if (!hasToken()) return;
  if (ids.length > 0) eventKinds.find((kind) => kind.name === spec.name)?.queueDelete(ids);
  requestAutoSync();
}

const SYNC_TASK_TIMEOUT_MS = 30000;
const enqueueSync = createSerialQueue(SYNC_TASK_TIMEOUT_MS);
let autoSyncWaiting = false;
let pullRequested = false;

/** @returns {boolean} whether an edit dialog is open, so a pull must not change the entries under it */
const isEditing = () => document.querySelector('dialog[open]') !== null;

/**
 * Push queued deletes and local changes, then pull if requested.
 * Confirm successful pushes only. Pulls alone stay silent.
 *
 * @returns {Promise<void>}
 */
async function autoSync() {
  autoSyncWaiting = false;
  const pull = pullRequested;
  pullRequested = false;
  const token = getToken();
  if (!token || !navigator.onLine) return;
  try {
    const deletes = await flushAllDeletes(eventKinds, token);
    const pending = pendingUploads(eventKinds);
    const synced = hasNothingToUpload(pending)
      ? deletes.confirmed > 0
      : (await uploadPending(eventKinds, pending, token)).success;
    if (pull) await downloadAll(eventKinds, token, () => getToken() === token && !isEditing());
    if (synced && deletes.remaining === 0 && getToken() === token) {
      toast('✓ Synced to cloud');
    }
    void refreshBackendStatus();
  } catch (error) {
    console.error('Automatic sync failed:', error);
    if (getToken() === token && /** @type {{status?: number}} */ (error)?.status === 401) showSessionExpired();
  }
}

/**
 * Syncs soon: pushes local changes and, with `pull`, also fetches the cloud's.
 * Calls made while a run is already waiting join it.
 *
 * @param {{ pull?: boolean }} [options]
 * @returns {void}
 */
export function requestAutoSync({ pull = false } = {}) {
  if (pull) pullRequested = true;
  if (autoSyncWaiting) return;
  autoSyncWaiting = true;
  void enqueueSync(autoSync);
}

/** @param {string[]} ids @returns {Promise<void>} */
export const deleteEventsFromCloud = (ids) => deleteFromCloud(eventKindSpecs.asthma, ids);

/** @param {string[]} ids @returns {Promise<void>} */
export const deleteRitalinEventsFromCloud = (ids) => deleteFromCloud(eventKindSpecs.ritalin, ids);

/** @param {string[]} ids @returns {Promise<void>} */
export const deleteWorkEventsFromCloud = (ids) => deleteFromCloud(eventKindSpecs.work, ids);

/**
 * @typedef {Object} SyncServiceOptions
 * @property {() => UsageEvent[]} getEntries
 * @property {(entries: UsageEvent[]) => void} setEntries
 * @property {() => RitalinEvent[]} getRitalinEntries
 * @property {(entries: RitalinEvent[]) => void} setRitalinEntries
 * @property {() => WorkEvent[]} getWorkEntries
 * @property {(entries: WorkEvent[]) => void} setWorkEntries
 * @property {(entries: UsageEvent[]) => void} onSynced
 * @property {(entries: RitalinEvent[]) => void} onRitalinSynced
 * @property {(entries: WorkEvent[]) => void} onWorkSynced
 * @property {() => void} onLocalDataCleared
 */

/**
 * @param {SyncServiceOptions} options
 * @returns {void}
 */
export function initSyncService({ getEntries, setEntries, getRitalinEntries, setRitalinEntries, getWorkEntries, setWorkEntries, onSynced, onRitalinSynced, onWorkSynced, onLocalDataCleared }) {
  eventKinds = [
    makeEventKind(eventKindSpecs.asthma, { getEntries, setEntries, onSynced }),
    makeEventKind(eventKindSpecs.ritalin, { getEntries: getRitalinEntries, setEntries: setRitalinEntries, onSynced: onRitalinSynced }),
    makeEventKind(eventKindSpecs.work, { getEntries: getWorkEntries, setEntries: setWorkEntries, onSynced: onWorkSynced })
  ];
  _onLocalDataCleared = onLocalDataCleared;

  generateCodeBtn.addEventListener('click', generateCode);
  completeSetupBtn.addEventListener('click', completeSetup);
  enterTokenBtn.addEventListener('click', () => {
    const token = tokenInput.value.trim();
    if (!token) {
      toast('Please paste a token');
      return;
    }
    setToken(token);
    tokenInput.value = '';
    updateSyncStatus();
    toast('Cloud sync connected!');
  });
  recoveryUi = initRecoveryUi({ onTokenChanged: updateSyncStatus });
  passkeysUi = initPasskeysUi({ onTokenChanged: updateSyncStatus });
  disconnectBtn.addEventListener('click', disconnectSync);
  clearLocalDataBtn.addEventListener('click', clearLocalData);
  showCodeBtn.addEventListener('click', showCode);
  syncFromCloudBtn.addEventListener('click', syncFromCloud);
  syncToCloudBtn.addEventListener('click', syncToCloud);

  codeInput.addEventListener('keypress', (e) => {
    if (e.key === 'Enter') {
      completeSetup();
    }
  });

  updateSyncStatus();
  void checkLoginOnStartup();
  requestAutoSync({ pull: true });
  window.addEventListener('online', () => requestAutoSync({ pull: true }));
  document.addEventListener('visibilitychange', () => {
    if (document.visibilityState === 'visible') requestAutoSync({ pull: true });
  });
}
