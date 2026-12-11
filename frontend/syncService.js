import { reconcile, unsyncedEntries } from './tracker.js';
import { saveEntries, saveRitalinEntries, saveWorkEntries, getToken, setToken, clearToken, hasToken, loadAsthmaSyncedIds, saveAsthmaSyncedIds, loadRitalinSyncedIds, saveRitalinSyncedIds, loadWorkSyncedIds, saveWorkSyncedIds } from './storage.js';
import { apiGenerateCode, apiGenerateToken, apiFetchCode, apiUploadEvents, apiDownloadEvents, apiUploadRitalinEvents, apiDownloadRitalinEvents, apiDeleteEvents, apiDeleteRitalinEvents, apiUploadWorkEvents, apiDownloadWorkEvents, apiDeleteWorkEvents, apiFetchStatus } from './api.js';
import { toast, updateSyncStatus as renderSyncStatus, renderBackendWarning } from './ui.js';
import { backendWarning } from './backendStatus.js';
import { activateRecoveryCodes, codeSignInEnabled, createRecoveryCodes, listPasskeys, listSessions, passkeysSupported, redeemRecoveryCode, registerPasskey, removePasskey, renamePasskey, revokeSession, signInWithPasskey } from './passkeys.js';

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
const passkeyRegisterBtn = /** @type {HTMLButtonElement} */ (document.getElementById('passkey-register'));
const passkeySignInBtn = /** @type {HTMLButtonElement} */ (document.getElementById('passkey-sign-in'));
const passkeyDetails = /** @type {HTMLDetailsElement} */ (document.getElementById('passkey-details'));
const passkeyList = /** @type {HTMLElement} */ (document.getElementById('passkey-list'));
const passkeyListStatus = /** @type {HTMLElement} */ (document.getElementById('passkey-list-status'));
const passkeyLabel = /** @type {HTMLInputElement} */ (document.getElementById('passkey-label'));
const recoveryGenerate = /** @type {HTMLButtonElement} */ (document.getElementById('recovery-generate'));
const recoveryPending = /** @type {HTMLElement} */ (document.getElementById('recovery-pending'));
const recoveryCodes = /** @type {HTMLElement} */ (document.getElementById('recovery-codes'));
const recoveryConfirm = /** @type {HTMLButtonElement} */ (document.getElementById('recovery-confirm'));
const recoveryCopy = /** @type {HTMLButtonElement} */ (document.getElementById('recovery-copy'));
const recoveryCancel = /** @type {HTMLButtonElement} */ (document.getElementById('recovery-cancel'));
const recoveryInput = /** @type {HTMLInputElement} */ (document.getElementById('recovery-input'));
const recoverySignIn = /** @type {HTMLButtonElement} */ (document.getElementById('recovery-sign-in'));
const sessionsDetails = /** @type {HTMLDetailsElement} */ (document.getElementById('sessions-details'));
const sessionsList = /** @type {HTMLElement} */ (document.getElementById('sessions-list'));
const sessionsStatus = /** @type {HTMLElement} */ (document.getElementById('sessions-status'));
const syncFromCloudBtn = /** @type {HTMLButtonElement} */ (document.getElementById('sync-from-cloud'));
const syncToCloudBtn = /** @type {HTMLButtonElement} */ (document.getElementById('sync-to-cloud'));
const syncCollapses = /** @type {NodeListOf<HTMLDetailsElement>} */ (document.querySelectorAll('.sync-collapse'));
if (syncCollapses.length > 0) {
  const mobile = window.matchMedia('(max-width: 600px)');
  const applyCollapse = () => { syncCollapses.forEach(d => { d.open = !mobile.matches; }); };
  applyCollapse();
  mobile.addEventListener('change', applyCollapse);
}

/**
 * What sync needs to know about one kind of event, with the type of the
 * events hidden behind closures so the kinds can live in one array.
 *
 * @typedef {Object} EventKind
 * @property {keyof EventCounts} name
 * @property {() => PendingUpload} prepareUpload
 * @property {(token: string) => Promise<() => AppliedDownload>} download
 *   Fetches the cloud events; the returned function reconciles them into local storage.
 * @property {(token: string, ids: string[]) => Promise<void>} remove
 * @property {() => void} clearLocal
 */

/**
 * @typedef {Object} PendingUpload
 * @property {number} count
 * @property {(token: string) => Promise<UploadResult>} upload
 * @property {() => void} markSynced
 */

/** @typedef {{ added: number, removed: number }} AppliedDownload */

/** @typedef {{ asthma: number, ritalin: number, work: number }} EventCounts */

/**
 * @template {UsageEvent | RitalinEvent | WorkEvent} T
 * @typedef {Object} EventKindSpec
 * @property {keyof EventCounts} name
 * @property {(entries: T[]) => void} saveEntries
 * @property {() => Set<string>} loadSyncedIds
 * @property {(ids: Set<string>) => void} saveSyncedIds
 * @property {(token: string, events: T[]) => Promise<UploadResult>} apiUpload
 * @property {(token: string) => Promise<{ events: T[] }>} apiDownload
 * @property {(token: string, ids: string[]) => Promise<void>} apiDelete
 */

/**
 * @template {UsageEvent | RitalinEvent | WorkEvent} T
 * @typedef {Object} EventKindBinding
 * @property {() => T[]} getEntries
 * @property {(entries: T[]) => void} setEntries
 * @property {(entries: T[]) => void} onSynced
 */

/** @type {{ asthma: EventKindSpec<UsageEvent>, ritalin: EventKindSpec<RitalinEvent>, work: EventKindSpec<WorkEvent> }} */
const eventKindSpecs = {
  asthma: {
    name: 'asthma',
    saveEntries,
    loadSyncedIds: loadAsthmaSyncedIds,
    saveSyncedIds: saveAsthmaSyncedIds,
    apiUpload: apiUploadEvents,
    apiDownload: apiDownloadEvents,
    apiDelete: apiDeleteEvents
  },
  ritalin: {
    name: 'ritalin',
    saveEntries: saveRitalinEntries,
    loadSyncedIds: loadRitalinSyncedIds,
    saveSyncedIds: saveRitalinSyncedIds,
    apiUpload: apiUploadRitalinEvents,
    apiDownload: apiDownloadRitalinEvents,
    apiDelete: apiDeleteRitalinEvents
  },
  work: {
    name: 'work',
    saveEntries: saveWorkEntries,
    loadSyncedIds: loadWorkSyncedIds,
    saveSyncedIds: saveWorkSyncedIds,
    apiUpload: apiUploadWorkEvents,
    apiDownload: apiDownloadWorkEvents,
    apiDelete: apiDeleteWorkEvents
  }
};

const noUpload = { successCount: 0, errorCount: 0 };

/**
 * @template {UsageEvent | RitalinEvent | WorkEvent} T
 * @param {EventKindSpec<T>} spec
 * @param {EventKindBinding<T>} binding
 * @returns {EventKind}
 */
function makeEventKind(spec, { getEntries, setEntries, onSynced }) {
  return {
    name: spec.name,
    prepareUpload() {
      const syncedIds = spec.loadSyncedIds();
      const pending = unsyncedEntries(getEntries(), syncedIds);
      return {
        count: pending.length,
        upload: (token) => pending.length > 0 ? spec.apiUpload(token, pending) : Promise.resolve(noUpload),
        markSynced: () => spec.saveSyncedIds(new Set([...syncedIds, ...pending.map((e) => e.id)]))
      };
    },
    async download(token) {
      const { events } = await spec.apiDownload(token);
      return () => {
        const { entries, added, removed } = reconcile(getEntries(), events, spec.loadSyncedIds());
        if (added > 0 || removed > 0) {
          setEntries(entries);
          spec.saveEntries(entries);
          onSynced(entries);
        }
        spec.saveSyncedIds(new Set(events.map((e) => e.id)));
        return { added, removed };
      };
    },
    remove: (token, ids) => spec.apiDelete(token, ids),
    clearLocal() {
      setEntries([]);
      spec.saveEntries([]);
    }
  };
}

/** @type {EventKind[]} */
let eventKinds = [];
/** @type {(() => void) | undefined} */
let _onLocalDataCleared;
let passkeyListRequest = 0;
let sessionsRequest = 0;
/** @type {{token: string, batchId: string} | null} */
let pendingRecovery = null;

function clearRecovery() {
  pendingRecovery = null;
  recoveryCodes.textContent = '';
  recoveryPending.hidden = true;
}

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
  if (pendingRecovery && pendingRecovery.token !== getToken()) clearRecovery();
  passkeyListRequest++;
  sessionsRequest++;
  sessionsList.replaceChildren();
  sessionsStatus.textContent = '';
  if (hasToken() && sessionsDetails.open) void refreshSessions();
  passkeyList.replaceChildren();
  passkeyListStatus.textContent = '';
  if (hasToken() && passkeyDetails.open) void refreshPasskeys();
  renderSyncStatus(hasToken(), {
    syncStatusText, syncStatusDot, syncSetupSection, syncConfiguredSection,
    syncFromCloudBtn, syncToCloudBtn
  });
}

/** @returns {Promise<void>} */
async function refreshPasskeys() {
  const token = getToken();
  if (!token) return;
  const request = ++passkeyListRequest;
  passkeyList.replaceChildren();
  passkeyListStatus.textContent = 'Loading passkeys...';
  try {
    const passkeys = await listPasskeys(token);
    if (getToken() !== token || request !== passkeyListRequest) return;
    passkeyListStatus.textContent = passkeys.length ? '' : 'No passkeys yet.';
    for (const passkey of passkeys) {
      const item = document.createElement('li');
      const description = document.createElement('span');
      const date = new Date(passkey.created_at);
      description.textContent = `${passkey.label} — added ${Number.isNaN(date.getTime()) ? passkey.created_at : date.toLocaleDateString()}`;
      const rename = document.createElement('button');
      rename.type = 'button';
      rename.textContent = 'Rename';
      rename.setAttribute('aria-label', `Rename ${passkey.label}`);
      rename.addEventListener('click', async () => {
        const label = window.prompt('Passkey name (up to 80 characters)', passkey.label);
        if (label === null) return;
        if (!label.trim() || label.trim().length > 80) { toast('Enter a name of 1 to 80 characters.'); return; }
        try {
          await renamePasskey(token, passkey.id, label.trim());
          if (getToken() === token) await refreshPasskeys();
        } catch (error) {
          toast('Could not rename passkey. Check your connection.');
          console.error('Passkey rename failed:', error);
        }
      });
      item.append(description, document.createTextNode(' '), rename);
      const remove = document.createElement('button');
      remove.type = 'button';
      remove.textContent = 'Remove';
      remove.setAttribute('aria-label', `Remove ${passkey.label}`);
      remove.disabled = !passkeysSupported();
      remove.addEventListener('click', async () => {
        if (!window.confirm(`Remove ${passkey.label}? Devices already signed in will stay signed in.`)) return;
        remove.disabled = true;
        try {
          const proof = await signInWithPasskey(true);
          if (getToken() !== token) return;
          await removePasskey(token, passkey.id, proof);
          toast('Passkey removed. Signed-in sessions remain active.');
          await refreshPasskeys();
        } catch (error) {
          toast(error instanceof Error ? error.message : 'Could not remove passkey.');
        } finally { remove.disabled = false; }
      });
      item.append(document.createTextNode(' '), remove);
      passkeyList.append(item);
    }
  } catch (error) {
    if (getToken() !== token || request !== passkeyListRequest) return;
    passkeyListStatus.textContent = 'Could not load passkeys. Check your connection and reopen this section.';
    console.error('Passkey list failed:', error);
  }
}

/** @returns {Promise<void>} */
async function refreshSessions() {
  const token = getToken();
  if (!token) return;
  const request = ++sessionsRequest;
  sessionsList.replaceChildren();
  sessionsStatus.textContent = 'Loading sessions...';
  try {
    const sessions = await listSessions(token);
    if (getToken() !== token || request !== sessionsRequest) return;
    sessionsStatus.textContent = sessions.length ? '' : 'No sessions found.';
    for (const session of sessions) {
      const item = document.createElement('li');
      const date = new Date(session.created_at);
      const description = document.createElement('span');
      description.textContent = `Session from ${Number.isNaN(date.getTime()) ? session.created_at : date.toLocaleDateString()}${session.current ? ' (this session)' : ''}${session.legacy ? ' (legacy, may be shared)' : ''}`;
      const revoke = document.createElement('button');
      revoke.type = 'button';
      revoke.textContent = 'Revoke';
      revoke.setAttribute('aria-label', `Revoke ${description.textContent}`);
      revoke.disabled = !passkeysSupported();
      revoke.addEventListener('click', async () => {
        if (!window.confirm('Revoke this session? All devices sharing it will be signed out. Local data stays on those devices.')) return;
        revoke.disabled = true;
        try {
          const proof = await signInWithPasskey(true);
          if (getToken() !== token) return;
          await revokeSession(token, session.id, proof);
          if (session.current && getToken() === token) { clearToken(); updateSyncStatus(); }
          else if (getToken() === token) await refreshSessions();
          toast('Session revoked.');
        } catch { toast('Could not revoke session. Verify your passkey and try again.'); }
        finally { revoke.disabled = false; }
      });
      item.append(description, document.createTextNode(' '), revoke);
      sessionsList.append(item);
    }
  } catch {
    if (getToken() === token && request === sessionsRequest) sessionsStatus.textContent = 'Could not load sessions. Check your connection and reopen this section.';
  }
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
      renderSyncStatus(false, {
        syncStatusText, syncStatusDot, syncSetupSection, syncConfiguredSection,
        syncFromCloudBtn, syncToCloudBtn
      });
      if (syncStatusText) syncStatusText.textContent = 'Session expired — reconnect';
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

/**
 * @param {EventCounts} counts
 * @returns {string}
 */
function describeCombinedCount({ asthma, ritalin, work }) {
  const parts = [];
  if (asthma > 0) parts.push(`${asthma} asthma`);
  if (ritalin > 0) parts.push(`${ritalin} ritalin`);
  if (work > 0) parts.push(`${work} work`);
  const noun = (asthma + ritalin + work) === 1 ? 'event' : 'events';
  return `${parts.join(' + ')} ${noun}`;
}

/**
 * @param {EventCounts} added
 * @param {number} removed
 * @returns {string}
 */
function describeDownload(added, removed) {
  const parts = [];
  if (added.asthma + added.ritalin + added.work > 0) parts.push(`Synced ${describeCombinedCount(added)} from cloud`);
  if (removed > 0) parts.push(`Removed ${removed} deleted on another device`);
  return parts.length === 0 ? 'Already in sync' : `✓ ${parts.join('. ')}`;
}

/**
 * @param {EventKind[]} kinds
 * @param {number[]} values  One value per kind, in order.
 * @returns {EventCounts}
 */
function countsByKind(kinds, values) {
  return /** @type {EventCounts} */ (Object.fromEntries(kinds.map((kind, i) => [kind.name, values[i]])));
}

/** @returns {Promise<void>} */
async function syncToCloud() {
  const token = getToken();
  if (!token) {
    toast('Please set up cloud sync first');
    return;
  }

  const pending = eventKinds.map((kind) => kind.prepareUpload());

  if (pending.every((p) => p.count === 0)) {
    toast('Nothing new to sync');
    return;
  }

  try {
    syncToCloudBtn.disabled = true;
    syncToCloudBtn.textContent = 'Syncing...';

    const results = await Promise.all(pending.map((p) => p.upload(token)));
    pending.forEach((p) => p.markSynced());

    const totalErrors = results.reduce((sum, r) => sum + r.errorCount, 0);
    const totalSuccess = results.reduce((sum, r) => sum + r.successCount, 0);

    if (totalErrors === 0) {
      toast(`✓ Synced ${describeCombinedCount(countsByKind(eventKinds, results.map((r) => r.successCount)))} to cloud`);
    } else if (totalSuccess > 0) {
      toast(`⚠ Synced ${totalSuccess} events, ${totalErrors} failed`);
    } else {
      toast('✗ Sync failed. Check your connection.');
    }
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
async function syncFromCloud() {
  const token = getToken();
  if (!token) {
    toast('Please set up cloud sync first');
    return;
  }

  try {
    syncFromCloudBtn.disabled = true;
    syncFromCloudBtn.textContent = 'Syncing...';

    const downloads = await Promise.all(eventKinds.map((kind) => kind.download(token)));
    const applied = downloads.map((apply) => apply());

    toast(describeDownload(
      countsByKind(eventKinds, applied.map((a) => a.added)),
      applied.reduce((sum, a) => sum + a.removed, 0)
    ));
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
  const token = getToken();
  if (!token || ids.length === 0) return;
  try {
    await spec.apiDelete(token, ids);
  } catch (error) {
    toast('Deleted locally, but cloud delete failed. Sync may restore this event.');
    console.error(`Failed to delete ${spec.name} events from cloud:`, { ids, error });
  }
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
  disconnectBtn.addEventListener('click', disconnectSync);
  clearLocalDataBtn.addEventListener('click', clearLocalData);
  showCodeBtn.addEventListener('click', showCode);
  passkeyDetails.addEventListener('toggle', () => { if (passkeyDetails.open) void refreshPasskeys(); });
  sessionsDetails.addEventListener('toggle', () => { if (sessionsDetails.open) void refreshSessions(); });
  const supported = passkeysSupported();
  recoveryGenerate.disabled = !supported;
  recoveryGenerate.addEventListener('click', async () => {
    const token = getToken();
    if (!token) return;
    recoveryGenerate.disabled = true;
    try {
      const verificationToken = await signInWithPasskey(true);
      if (getToken() !== token) return;
      const batch = await createRecoveryCodes(token, verificationToken);
      if (getToken() !== token) return;
      pendingRecovery = { token, batchId: batch.batch_id };
      recoveryCodes.textContent = batch.codes.join('\n');
      recoveryPending.hidden = false;
    } catch (error) {
      toast('Could not create recovery codes. Verify your passkey and try again.');
      console.error('Recovery code creation failed:', error);
    } finally {
      recoveryGenerate.disabled = false;
    }
  });
  recoveryCopy.addEventListener('click', async () => {
    try { await navigator.clipboard.writeText(recoveryCodes.textContent || ''); toast('Recovery codes copied.'); }
    catch { toast('Could not copy. Select and copy the codes instead.'); }
  });
  recoveryCancel.addEventListener('click', clearRecovery);
  recoveryConfirm.addEventListener('click', async () => {
    const pending = pendingRecovery;
    if (!pending || getToken() !== pending.token) return;
    recoveryConfirm.disabled = true;
    try {
      await activateRecoveryCodes(pending.token, pending.batchId);
      if (pendingRecovery !== pending) return;
      clearRecovery();
      toast('Recovery codes saved.');
    } catch (error) {
      toast('Could not confirm recovery codes. Try again before they expire.');
      console.error('Recovery code activation failed:', error);
    } finally { recoveryConfirm.disabled = false; }
  });
  recoverySignIn.addEventListener('click', async () => {
    const value = recoveryInput.value.trim();
    if (!value) { toast('Enter a recovery code.'); return; }
    const previousToken = getToken();
    recoverySignIn.disabled = true;
    try {
      const token = await redeemRecoveryCode(value);
      recoveryInput.value = '';
      if (getToken() !== previousToken) return;
      setToken(token);
      updateSyncStatus();
      toast('Connected. Set up a passkey on this device.');
    } catch {
      toast('Recovery failed. Check your code or try another; wait if you have tried several times.');
    } finally { recoverySignIn.disabled = false; }
  });
  passkeyRegisterBtn.disabled = !supported;
  passkeySignInBtn.disabled = !supported;
  if (!supported) {
    passkeyRegisterBtn.title = 'Passkeys are not available on this device.';
    passkeySignInBtn.title = 'Passkeys are not available on this device.';
  }
  passkeyRegisterBtn.addEventListener('click', async () => {
    const token = getToken();
    if (!token) return;
    passkeyRegisterBtn.disabled = true;
    try {
      await registerPasskey(token, passkeyLabel.value.trim());
      passkeyLabel.value = '';
      toast('Passkey set up. Keep your existing sign-in method for recovery.');
      if (getToken() === token) await refreshPasskeys();
    } catch (error) {
      toast('Could not set up passkey. Check your connection or try again.');
      console.error('Passkey registration failed:', error);
    } finally {
      passkeyRegisterBtn.disabled = false;
    }
  });
  passkeySignInBtn.addEventListener('click', async () => {
    const previousToken = getToken();
    passkeySignInBtn.disabled = true;
    try {
      const token = await signInWithPasskey();
      if (getToken() !== previousToken) return;
      setToken(token);
      updateSyncStatus();
      toast('Cloud sync connected!');
    } catch (error) {
      toast('Could not sign in with passkey. Check your connection or try again.');
      console.error('Passkey sign-in failed:', error);
    } finally {
      passkeySignInBtn.disabled = false;
    }
  });
  syncFromCloudBtn.addEventListener('click', syncFromCloud);
  syncToCloudBtn.addEventListener('click', syncToCloud);

  codeInput.addEventListener('keypress', (e) => {
    if (e.key === 'Enter') {
      completeSetup();
    }
  });

  updateSyncStatus();
  void checkLoginOnStartup();
}
