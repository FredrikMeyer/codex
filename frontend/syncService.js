import { reconcile, unsyncedEntries } from './tracker.js';
import { saveEntries, saveRitalinEntries, saveWorkEntries, getToken, setToken, clearToken, hasToken, loadAsthmaSyncedIds, saveAsthmaSyncedIds, loadRitalinSyncedIds, saveRitalinSyncedIds, loadWorkSyncedIds, saveWorkSyncedIds } from './storage.js';
import { apiGenerateCode, apiGenerateToken, apiFetchCode, apiUploadEvents, apiDownloadEvents, apiUploadRitalinEvents, apiDownloadRitalinEvents, apiDeleteEvents, apiDeleteRitalinEvents, apiUploadWorkEvents, apiDownloadWorkEvents, apiDeleteWorkEvents } from './api.js';
import { toast, updateSyncStatus as renderSyncStatus } from './ui.js';
import { activateRecoveryCodes, codeSignInEnabled, createRecoveryCodes, disableCodeSignIn, listPasskeys, listSessions, passkeysSupported, redeemRecoveryCode, registerPasskey, removePasskey, renamePasskey, revokeSession, signInWithPasskey } from './passkeys.js';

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
const codeSignInDetails = /** @type {HTMLDetailsElement} */ (document.getElementById('code-signin-details'));
const codeSignInStatus = /** @type {HTMLElement} */ (document.getElementById('code-signin-status'));
const codeSignInDisable = /** @type {HTMLButtonElement} */ (document.getElementById('code-signin-disable'));
const syncFromCloudBtn = /** @type {HTMLButtonElement} */ (document.getElementById('sync-from-cloud'));
const syncToCloudBtn = /** @type {HTMLButtonElement} */ (document.getElementById('sync-to-cloud'));
const syncCollapses = /** @type {NodeListOf<HTMLDetailsElement>} */ (document.querySelectorAll('.sync-collapse'));
if (syncCollapses.length > 0) {
  const mobile = window.matchMedia('(max-width: 600px)');
  const applyCollapse = () => { syncCollapses.forEach(d => { d.open = !mobile.matches; }); };
  applyCollapse();
  mobile.addEventListener('change', applyCollapse);
}

/** @type {(() => UsageEvent[]) | undefined} */
let _getEntries;
/** @type {((entries: UsageEvent[]) => void) | undefined} */
let _setEntries;
/** @type {(() => RitalinEvent[]) | undefined} */
let _getRitalinEntries;
/** @type {((entries: RitalinEvent[]) => void) | undefined} */
let _setRitalinEntries;
/** @type {(() => WorkEvent[]) | undefined} */
let _getWorkEntries;
/** @type {((entries: WorkEvent[]) => void) | undefined} */
let _setWorkEntries;
/** @type {((entries: UsageEvent[]) => void) | undefined} */
let _onSynced;
/** @type {((entries: RitalinEvent[]) => void) | undefined} */
let _onRitalinSynced;
/** @type {((entries: WorkEvent[]) => void) | undefined} */
let _onWorkSynced;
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

/** @returns {void} */
function updateSyncStatus() {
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
    if (_setEntries) _setEntries([]);
    saveEntries([]);
    if (_setRitalinEntries) _setRitalinEntries([]);
    saveRitalinEntries([]);
    if (_setWorkEntries) _setWorkEntries([]);
    saveWorkEntries([]);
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

/** @typedef {{ asthma: number, ritalin: number, work: number }} EventCounts */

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

/** @returns {Promise<void>} */
async function syncToCloud() {
  const token = getToken();
  if (!token) {
    toast('Please set up cloud sync first');
    return;
  }

  const asthmaSyncedIds = loadAsthmaSyncedIds();
  const ritalinSyncedIds = loadRitalinSyncedIds();
  const workSyncedIds = loadWorkSyncedIds();
  const asthmaEntries = unsyncedEntries(_getEntries ? _getEntries() : [], asthmaSyncedIds);
  const ritalinEntries = unsyncedEntries(_getRitalinEntries ? _getRitalinEntries() : [], ritalinSyncedIds);
  const workEntries = unsyncedEntries(_getWorkEntries ? _getWorkEntries() : [], workSyncedIds);

  if (asthmaEntries.length === 0 && ritalinEntries.length === 0 && workEntries.length === 0) {
    toast('Nothing new to sync');
    return;
  }

  try {
    syncToCloudBtn.disabled = true;
    syncToCloudBtn.textContent = 'Syncing...';

    const asthmaUpload = asthmaEntries.length > 0
      ? apiUploadEvents(token, asthmaEntries)
      : Promise.resolve({ successCount: 0, errorCount: 0 });
    const ritalinUpload = ritalinEntries.length > 0
      ? apiUploadRitalinEvents(token, ritalinEntries)
      : Promise.resolve({ successCount: 0, errorCount: 0 });

    const workUpload = workEntries.length > 0
      ? apiUploadWorkEvents(token, workEntries)
      : Promise.resolve({ successCount: 0, errorCount: 0 });

    const [asthmaResult, ritalinResult, workResult] = await Promise.all([asthmaUpload, ritalinUpload, workUpload]);
    saveAsthmaSyncedIds(new Set([...asthmaSyncedIds, ...asthmaEntries.map((e) => e.id)]));
    saveRitalinSyncedIds(new Set([...ritalinSyncedIds, ...ritalinEntries.map((e) => e.id)]));
    saveWorkSyncedIds(new Set([...workSyncedIds, ...workEntries.map((e) => e.id)]));

    const totalErrors = asthmaResult.errorCount + ritalinResult.errorCount + workResult.errorCount;
    const totalSuccess = asthmaResult.successCount + ritalinResult.successCount + workResult.successCount;

    if (totalErrors === 0) {
      toast(`✓ Synced ${describeCombinedCount({ asthma: asthmaResult.successCount, ritalin: ritalinResult.successCount, work: workResult.successCount })} to cloud`);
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

    const [asthmaData, ritalinData, workData] = await Promise.all([
      apiDownloadEvents(token),
      apiDownloadRitalinEvents(token),
      apiDownloadWorkEvents(token)
    ]);

    const asthma = reconcile(_getEntries ? _getEntries() : [], asthmaData.events, loadAsthmaSyncedIds());
    if (asthma.added > 0 || asthma.removed > 0) {
      if (_setEntries) _setEntries(asthma.entries);
      saveEntries(asthma.entries);
      if (_onSynced) _onSynced(asthma.entries);
    }
    saveAsthmaSyncedIds(new Set(asthmaData.events.map((e) => e.id)));

    const ritalin = reconcile(_getRitalinEntries ? _getRitalinEntries() : [], ritalinData.events, loadRitalinSyncedIds());
    if (ritalin.added > 0 || ritalin.removed > 0) {
      if (_setRitalinEntries) _setRitalinEntries(ritalin.entries);
      saveRitalinEntries(ritalin.entries);
      if (_onRitalinSynced) _onRitalinSynced(ritalin.entries);
    }
    saveRitalinSyncedIds(new Set(ritalinData.events.map((e) => e.id)));

    const work = reconcile(_getWorkEntries ? _getWorkEntries() : [], workData.events, loadWorkSyncedIds());
    if (work.added > 0 || work.removed > 0) {
      if (_setWorkEntries) _setWorkEntries(work.entries);
      saveWorkEntries(work.entries);
      if (_onWorkSynced) _onWorkSynced(work.entries);
    }
    saveWorkSyncedIds(new Set(workData.events.map((e) => e.id)));

    toast(describeDownload(
      { asthma: asthma.added, ritalin: ritalin.added, work: work.added },
      asthma.removed + ritalin.removed + work.removed
    ));
  } catch (error) {
    toast(/** @type {Error} */ (error).message || 'Sync failed. Check your connection.');
    console.error('Sync from cloud error:', error);
  } finally {
    syncFromCloudBtn.disabled = false;
    syncFromCloudBtn.textContent = 'Sync from Cloud';
  }
}

/**
 * @param {string[]} ids
 * @returns {Promise<void>}
 */
export async function deleteEventsFromCloud(ids) {
  const token = getToken();
  if (!token || ids.length === 0) return;
  try {
    await apiDeleteEvents(token, ids);
  } catch (error) {
    toast('Deleted locally, but cloud delete failed. Sync may restore this event.');
    console.error('Failed to delete events from cloud:', { ids, error });
  }
}

/**
 * @param {string[]} ids
 * @returns {Promise<void>}
 */
export async function deleteRitalinEventsFromCloud(ids) {
  const token = getToken();
  if (!token || ids.length === 0) return;
  try {
    await apiDeleteRitalinEvents(token, ids);
  } catch (error) {
    toast('Deleted locally, but cloud delete failed. Sync may restore this event.');
    console.error('Failed to delete ritalin events from cloud:', { ids, error });
  }
}

/**
 * @param {string[]} ids
 * @returns {Promise<void>}
 */
export async function deleteWorkEventsFromCloud(ids) {
  const token = getToken();
  if (!token || ids.length === 0) return;
  try {
    await apiDeleteWorkEvents(token, ids);
  } catch (error) {
    toast('Deleted locally, but cloud delete failed. Sync may restore this event.');
    console.error('Failed to delete work events from cloud:', { ids, error });
  }
}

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
  _getEntries = getEntries;
  _setEntries = setEntries;
  _getRitalinEntries = getRitalinEntries;
  _setRitalinEntries = setRitalinEntries;
  _getWorkEntries = getWorkEntries;
  _setWorkEntries = setWorkEntries;
  _onSynced = onSynced;
  _onRitalinSynced = onRitalinSynced;
  _onWorkSynced = onWorkSynced;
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
  codeSignInDetails.addEventListener('toggle', async () => {
    if (!codeSignInDetails.open) return;
    const token = getToken();
    if (!token) return;
    codeSignInDisable.disabled = true;
    codeSignInStatus.textContent = 'Checking sign-in settings...';
    try {
      const enabled = await codeSignInEnabled(token);
      if (token !== getToken()) return;
      codeSignInStatus.textContent = enabled ? 'Code sign-in is enabled.' : 'Code sign-in is disabled.';
      codeSignInDisable.hidden = !enabled;
      codeSignInDisable.disabled = !passkeysSupported();
    } catch { codeSignInStatus.textContent = 'Could not load sign-in settings.'; }
  });
  codeSignInDisable.addEventListener('click', async () => {
    const token = getToken();
    if (!token || !window.confirm('Disable six-character code sign-in for this account? Existing sessions stay signed in.')) return;
    codeSignInDisable.disabled = true;
    try {
      const proof = await signInWithPasskey(true);
      if (token !== getToken()) return;
      await disableCodeSignIn(token, proof);
      if (token !== getToken()) return;
      codeSignInStatus.textContent = 'Code sign-in is disabled.';
      codeSignInDisable.hidden = true;
      toast('Code sign-in disabled.');
    } catch (error) {
      toast(error instanceof Error ? error.message : 'Could not disable code sign-in.');
    } finally { codeSignInDisable.disabled = false; }
  });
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
