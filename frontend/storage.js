import { storageKey, tokenKey, RITALIN_KEY, ASTHMA_SYNCED_IDS_KEY, RITALIN_SYNCED_IDS_KEY, WORK_KEY, WORK_SYNCED_IDS_KEY, ASTHMA_PENDING_DELETES_KEY, RITALIN_PENDING_DELETES_KEY, WORK_PENDING_DELETES_KEY } from './config.js';

/** @returns {UsageEvent[]} */
export function loadEntries() {
  const raw = localStorage.getItem(storageKey);
  try {
    return raw ? JSON.parse(raw) : [];
  } catch (_) {
    return [];
  }
}

/** @param {UsageEvent[]} entries @returns {void} */
export function saveEntries(entries) {
  localStorage.setItem(storageKey, JSON.stringify(entries));
}

/** @returns {RitalinEvent[]} */
export function loadRitalinEntries() {
  const raw = localStorage.getItem(RITALIN_KEY);
  try {
    return raw ? JSON.parse(raw) : [];
  } catch (_) {
    return [];
  }
}

/** @param {RitalinEvent[]} entries @returns {void} */
export function saveRitalinEntries(entries) {
  localStorage.setItem(RITALIN_KEY, JSON.stringify(entries));
}

/** @returns {WorkEvent[]} */
export function loadWorkEntries() {
  const raw = localStorage.getItem(WORK_KEY);
  try {
    return raw ? JSON.parse(raw) : [];
  } catch (_) {
    return [];
  }
}

/** @param {WorkEvent[]} entries @returns {void} */
export function saveWorkEntries(entries) {
  localStorage.setItem(WORK_KEY, JSON.stringify(entries));
}

/** @returns {string | null} */
export function getToken() {
  return localStorage.getItem(tokenKey);
}

/** @param {string} token @returns {void} */
export function setToken(token) {
  if (!token) {
    throw new Error('Token cannot be empty');
  }
  localStorage.setItem(tokenKey, token);
  clearAccountSyncState();
  window.dispatchEvent(new Event('sync-session-changed'));
}

/** @returns {void} */
export function clearToken() {
  localStorage.removeItem(tokenKey);
  clearAccountSyncState();
  window.dispatchEvent(new Event('sync-session-changed'));
}

/** @param {string} key @returns {Set<string>} */
function loadIdSet(key) {
  try {
    return new Set(JSON.parse(localStorage.getItem(key) || '[]'));
  } catch (_) {
    return new Set();
  }
}

/** @returns {Set<string>} */
export function loadAsthmaSyncedIds() {
  return loadIdSet(ASTHMA_SYNCED_IDS_KEY);
}

/** @param {Set<string>} ids @returns {void} */
export function saveAsthmaSyncedIds(ids) {
  localStorage.setItem(ASTHMA_SYNCED_IDS_KEY, JSON.stringify([...ids]));
}

/** @returns {Set<string>} */
export function loadRitalinSyncedIds() {
  return loadIdSet(RITALIN_SYNCED_IDS_KEY);
}

/** @param {Set<string>} ids @returns {void} */
export function saveRitalinSyncedIds(ids) {
  localStorage.setItem(RITALIN_SYNCED_IDS_KEY, JSON.stringify([...ids]));
}

/** @returns {Set<string>} */
export function loadWorkSyncedIds() {
  return loadIdSet(WORK_SYNCED_IDS_KEY);
}

/** @param {Set<string>} ids @returns {void} */
export function saveWorkSyncedIds(ids) {
  localStorage.setItem(WORK_SYNCED_IDS_KEY, JSON.stringify([...ids]));
}

/** @returns {Set<string>} */
export function loadAsthmaPendingDeletes() {
  return loadIdSet(ASTHMA_PENDING_DELETES_KEY);
}

/** @param {Set<string>} ids @returns {void} */
export function saveAsthmaPendingDeletes(ids) {
  localStorage.setItem(ASTHMA_PENDING_DELETES_KEY, JSON.stringify([...ids]));
}

/** @returns {Set<string>} */
export function loadRitalinPendingDeletes() {
  return loadIdSet(RITALIN_PENDING_DELETES_KEY);
}

/** @param {Set<string>} ids @returns {void} */
export function saveRitalinPendingDeletes(ids) {
  localStorage.setItem(RITALIN_PENDING_DELETES_KEY, JSON.stringify([...ids]));
}

/** @returns {Set<string>} */
export function loadWorkPendingDeletes() {
  return loadIdSet(WORK_PENDING_DELETES_KEY);
}

/** @param {Set<string>} ids @returns {void} */
export function saveWorkPendingDeletes(ids) {
  localStorage.setItem(WORK_PENDING_DELETES_KEY, JSON.stringify([...ids]));
}

/**
 * Sync state belongs to one cloud account, so it is reset when the token changes.
 * Pending deletes are kept: after signing in again to the same account they must still reach the cloud,
 * and for another account they are harmless no-ops. @returns {void} */
function clearAccountSyncState() {
  localStorage.removeItem('sync-waiting-since');
  localStorage.removeItem(ASTHMA_SYNCED_IDS_KEY);
  localStorage.removeItem(RITALIN_SYNCED_IDS_KEY);
  localStorage.removeItem(WORK_SYNCED_IDS_KEY);
}

/** @returns {boolean} */
export function hasToken() {
  const token = getToken();
  return token !== null && token !== '';
}
