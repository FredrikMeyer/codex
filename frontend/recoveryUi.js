// Recovery-code UI: creating and confirming a batch of codes, and signing in with one.
import { getToken, setToken } from './storage.js';
import { toast } from './ui.js';
import { activateRecoveryCodes, createRecoveryCodes, passkeysSupported, redeemRecoveryCode, signInWithPasskey } from './passkeys.js';

const recoveryGenerate = /** @type {HTMLButtonElement} */ (document.getElementById('recovery-generate'));
const recoveryPending = /** @type {HTMLElement} */ (document.getElementById('recovery-pending'));
const recoveryCodes = /** @type {HTMLElement} */ (document.getElementById('recovery-codes'));
const recoveryConfirm = /** @type {HTMLButtonElement} */ (document.getElementById('recovery-confirm'));
const recoveryCopy = /** @type {HTMLButtonElement} */ (document.getElementById('recovery-copy'));
const recoveryCancel = /** @type {HTMLButtonElement} */ (document.getElementById('recovery-cancel'));
const recoveryInput = /** @type {HTMLInputElement} */ (document.getElementById('recovery-input'));
const recoverySignIn = /** @type {HTMLButtonElement} */ (document.getElementById('recovery-sign-in'));

/** @type {{token: string, batchId: string} | null} */
let pendingRecovery = null;

function clearRecovery() {
  pendingRecovery = null;
  recoveryCodes.textContent = '';
  recoveryPending.hidden = true;
}

/**
 * @param {{ onTokenChanged: () => void }} options
 * @returns {{ resetForCurrentToken: () => void }}
 */
export function initRecoveryUi({ onTokenChanged }) {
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
      onTokenChanged();
      toast('Connected. Set up a passkey on this device.');
    } catch {
      toast('Recovery failed. Check your code or try another; wait if you have tried several times.');
    } finally { recoverySignIn.disabled = false; }
  });

  return {
    /** Drops unconfirmed codes that were created for a different token. */
    resetForCurrentToken() {
      if (pendingRecovery && pendingRecovery.token !== getToken()) clearRecovery();
    }
  };
}
