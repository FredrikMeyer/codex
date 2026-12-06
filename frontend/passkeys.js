import { backendUrl } from './config.js';

/** @param {string} value @returns {Uint8Array<ArrayBuffer>} */
function decode(value) {
  const binary = atob(value.replace(/-/g, '+').replace(/_/g, '/').padEnd(Math.ceil(value.length / 4) * 4, '='));
  return Uint8Array.from(binary, c => c.charCodeAt(0));
}

/** @param {ArrayBuffer} value @returns {string} */
function encode(value) {
  return btoa(Array.from(new Uint8Array(value), b => String.fromCharCode(b)).join(''))
    .replace(/\+/g, '-').replace(/\//g, '_').replace(/=+$/, '');
}

/** @param {string} path @param {object} body @param {string | null} token */
async function post(path, body, token) {
  /** @type {Record<string, string>} */
  const headers = { 'Content-Type': 'application/json' };
  if (token) headers.Authorization = `Bearer ${token}`;
  const response = await fetch(`${backendUrl}${path}`, { method: 'POST', headers, body: JSON.stringify(body) });
  if (!response.ok) throw new Error('Could not complete passkey request. Please try again.');
  return response.json();
}

/** @returns {boolean} */
export function passkeysSupported() {
  return window.isSecureContext && typeof window.PublicKeyCredential !== 'undefined' && !!navigator.credentials;
}

/** @param {string} token @param {string} label @returns {Promise<void>} */
export async function registerPasskey(token, label) {
  const { challenge_id, options } = await post('/passkeys/register/options', {}, token);
  const publicKey = {
    ...options, challenge: decode(options.challenge),
    user: { ...options.user, id: decode(options.user.id) },
    excludeCredentials: (options.excludeCredentials || []).map((/** @type {any} */ item) => ({ ...item, id: decode(item.id) }))
  };
  const credential = /** @type {PublicKeyCredential | null} */ (await navigator.credentials.create({ publicKey }));
  if (!credential) throw new Error('Passkey creation cancelled.');
  const response = /** @type {AuthenticatorAttestationResponse} */ (credential.response);
  await post('/passkeys/register/verify', { challenge_id, label, credential: {
    id: credential.id, rawId: encode(credential.rawId), type: credential.type,
    response: { clientDataJSON: encode(response.clientDataJSON), attestationObject: encode(response.attestationObject),
      transports: typeof response.getTransports === 'function' ? response.getTransports() : [] }
  } }, token);
}

/** @param {string} token @returns {Promise<Array<{id: string, label: string, created_at: string}>>} */
export async function listPasskeys(token) {
  const response = await fetch(`${backendUrl}/passkeys`, { headers: { Authorization: `Bearer ${token}` } });
  if (!response.ok) throw new Error('Could not load passkeys.');
  return (await response.json()).passkeys;
}

/** @param {string} token @param {string} id @param {string} label @returns {Promise<void>} */
export async function renamePasskey(token, id, label) {
  await post('/passkeys/label', { id, label }, token);
}

/** @param {string} token @param {string} id @param {string} verificationToken @returns {Promise<void>} */
export async function removePasskey(token, id, verificationToken) {
  const response = await fetch(`${backendUrl}/passkeys/remove`, { method: 'POST', headers: { 'Content-Type': 'application/json', Authorization: `Bearer ${token}` }, body: JSON.stringify({ id, verification_token: verificationToken }) });
  if (!response.ok) {
    if (response.status === 409) throw new Error('To remove your last passkey, first sign in with a recovery code from your current set. At least one unused code must remain.');
    throw new Error('Could not remove passkey.');
  }
}

/** @param {string} token @returns {Promise<Array<{id: string, created_at: string, current: boolean, legacy: boolean}>>} */
export async function listSessions(token) {
  const response = await fetch(`${backendUrl}/sessions`, { headers: { Authorization: `Bearer ${token}` } });
  if (!response.ok) throw new Error('Could not load sessions.');
  return (await response.json()).sessions;
}

/** @param {string} token @param {string} id @param {string} verificationToken @returns {Promise<void>} */
export async function revokeSession(token, id, verificationToken) {
  await post('/sessions/revoke', { id, verification_token: verificationToken }, token);
}

/** @param {string} token @returns {Promise<boolean>} */
export async function codeSignInEnabled(token) {
  const response = await fetch(`${backendUrl}/code-signin`, { headers: { Authorization: `Bearer ${token}` } });
  if (!response.ok) throw new Error('Could not load sign-in settings.');
  return (await response.json()).enabled;
}

/** @param {string} token @param {string} verificationToken @returns {Promise<void>} */
export async function disableCodeSignIn(token, verificationToken) {
  const response = await fetch(`${backendUrl}/code-signin/disable`, { method: 'POST', headers: { 'Content-Type': 'application/json', Authorization: `Bearer ${token}` }, body: JSON.stringify({ verification_token: verificationToken }) });
  if (response.status === 409) throw new Error('First test a recovery code from your current set, leaving at least one unused.');
  if (!response.ok) throw new Error('Could not disable code sign-in.');
}

/** @param {string} token @param {string} verificationToken @returns {Promise<{batch_id: string, codes: string[]}>} */
export async function createRecoveryCodes(token, verificationToken) {
  return post('/recovery-codes/batches', { verification_token: verificationToken }, token);
}

/** @param {string} token @param {string} batchId @returns {Promise<void>} */
export async function activateRecoveryCodes(token, batchId) {
  await post('/recovery-codes/activate', { batch_id: batchId }, token);
}

/** @param {string} code @returns {Promise<string>} */
export async function redeemRecoveryCode(code) {
  const result = await post('/recovery-codes/redeem', { code }, null);
  return result.token;
}

/** @param {boolean} [verificationOnly] @returns {Promise<string>} */
export async function signInWithPasskey(verificationOnly = false) {
  const { challenge_id, options } = await post('/passkeys/login/options', {}, null);
  const publicKey = { ...options, challenge: decode(options.challenge),
    allowCredentials: (options.allowCredentials || []).map((/** @type {any} */ item) => ({ ...item, id: decode(item.id) })) };
  const credential = /** @type {PublicKeyCredential | null} */ (await navigator.credentials.get({ publicKey }));
  if (!credential) throw new Error('Passkey sign-in cancelled.');
  const response = /** @type {AuthenticatorAssertionResponse} */ (credential.response);
  const data = await post('/passkeys/login/verify', { challenge_id, verification_only: verificationOnly, credential: {
    id: credential.id, rawId: encode(credential.rawId), type: credential.type,
    response: { clientDataJSON: encode(response.clientDataJSON), authenticatorData: encode(response.authenticatorData),
      signature: encode(response.signature), userHandle: response.userHandle ? encode(response.userHandle) : null }
  } }, null);
  return data.token;
}
