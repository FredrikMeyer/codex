// Passkey and session UI: the passkey and session lists, plus registering and signing in with a passkey.
import { getToken, setToken, clearToken, hasToken } from './storage.js';
import { toast } from './ui.js';
import { listPasskeys, listSessions, passkeysSupported, registerPasskey, removePasskey, renamePasskey, revokeSession, signInWithPasskey } from './passkeys.js';

const passkeyRegisterBtn = /** @type {HTMLButtonElement} */ (document.getElementById('passkey-register'));
const passkeySignInBtn = /** @type {HTMLButtonElement} */ (document.getElementById('passkey-sign-in'));
const passkeyDetails = /** @type {HTMLDetailsElement} */ (document.getElementById('passkey-details'));
const passkeyList = /** @type {HTMLElement} */ (document.getElementById('passkey-list'));
const passkeyListStatus = /** @type {HTMLElement} */ (document.getElementById('passkey-list-status'));
const passkeyLabel = /** @type {HTMLInputElement} */ (document.getElementById('passkey-label'));
const sessionsDetails = /** @type {HTMLDetailsElement} */ (document.getElementById('sessions-details'));
const sessionsList = /** @type {HTMLElement} */ (document.getElementById('sessions-list'));
const sessionsStatus = /** @type {HTMLElement} */ (document.getElementById('sessions-status'));

let passkeyListRequest = 0;
let sessionsRequest = 0;
/** @type {() => void} */
let onTokenChanged = () => {};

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
          if (session.current && getToken() === token) { clearToken(); onTokenChanged(); }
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

/**
 * @param {{ onTokenChanged: () => void }} options
 * @returns {{ reset: () => void }}
 */
export function initPasskeysUi(options) {
  onTokenChanged = options.onTokenChanged;
  const supported = passkeysSupported();
  passkeyDetails.addEventListener('toggle', () => { if (passkeyDetails.open) void refreshPasskeys(); });
  sessionsDetails.addEventListener('toggle', () => { if (sessionsDetails.open) void refreshSessions(); });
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
      onTokenChanged();
      toast('Cloud sync connected!');
    } catch (error) {
      toast('Could not sign in with passkey. Check your connection or try again.');
      console.error('Passkey sign-in failed:', error);
    } finally {
      passkeySignInBtn.disabled = false;
    }
  });

  return {
    /** Clears both lists, invalidates in-flight loads, and reloads any list that is open. */
    reset() {
      passkeyListRequest++;
      sessionsRequest++;
      sessionsList.replaceChildren();
      sessionsStatus.textContent = '';
      if (hasToken() && sessionsDetails.open) void refreshSessions();
      passkeyList.replaceChildren();
      passkeyListStatus.textContent = '';
      if (hasToken() && passkeyDetails.open) void refreshPasskeys();
    }
  };
}
