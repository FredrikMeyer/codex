import { backendUrl } from './config.js';
import { getToken } from './storage.js';

const deviceKey = 'push-device-id';
const fingerprintKey = 'push-subscription-fingerprint';

/** @param {PushSubscription} subscription */
async function fingerprint(subscription) {
  const bytes = new TextEncoder().encode(JSON.stringify(subscription.toJSON()));
  return btoa(String.fromCharCode(...new Uint8Array(await crypto.subtle.digest('SHA-256', bytes))));
}

const panel = /** @type {HTMLDetailsElement} */ (document.getElementById('notifications'));
const form = /** @type {HTMLFormElement} */ (document.getElementById('push-form'));
const state = /** @type {HTMLElement} */ (document.getElementById('push-state'));
const status = /** @type {HTMLElement} */ (document.getElementById('push-status'));
/** @param {string} id */
const button = id => /** @type {HTMLButtonElement} */ (document.getElementById('push-' + id));
/** @param {string} id */
const input = id => /** @type {HTMLInputElement} */ (document.getElementById('push-' + id));
const zone = /** @type {HTMLSelectElement} */ (document.getElementById('push-zone'));
const work = /** @type {HTMLSelectElement} */ (document.getElementById('push-work'));

/** @returns {ReminderPreferences} */
function preferences() {
  return {
    work: work.value, at: input('at').value, monthEnd: input('month').checked,
    zone: zone.value, resume: input('resume').value || null,
    preventive: input('preventive').value || null, ritalin: input('ritalin').value || null,
    backup: input('backup').checked, report: input('report').checked
  };
}

/** @param {DeviceStatus} device */
function render(device) {
  button('save').textContent = device.enabled ? 'Save reminders' : 'Enable on this device';
  button('test').hidden = button('disable').hidden = !device.enabled;
  state.textContent = device.enabled ? 'On this device' : 'Off on this device';
  status.textContent = '';
  form.reset();
  const settings = device.preferences;
  if (!settings) return;
  work.value = settings.work;
  if (![...zone.options].some(o => o.value === settings.zone)) zone.add(new Option(settings.zone));
  zone.value = settings.zone;
  input('at').value = settings.at;
  input('month').checked = settings.monthEnd;
  input('resume').value = settings.resume || '';
  input('preventive').value = settings.preventive || '';
  input('ritalin').value = settings.ritalin || '';
  input('backup').checked = settings.backup;
  input('report').checked = settings.report;
  status.textContent = device.nextCheck ? 'Next check · ' + new Date(device.nextCheck).toLocaleString('en-GB', {
    timeZone: settings.zone, dateStyle: 'medium', timeStyle: 'short'
  }) + ' (' + settings.zone + ')' : 'No reminders scheduled. You can send a test.';
}

/** @param {string} token @param {string} path @param {string} [method] @param {object} [body] */
async function request(token, path, method = 'GET', body) {
  const response = await fetch(backendUrl + '/push/' + path, {
    method, cache: 'no-store', signal: AbortSignal.timeout(12000),
    headers: { Authorization: 'Bearer ' + token, 'Content-Type': 'application/json' },
    body: JSON.stringify(body)
  });
  if (!response.ok) throw new Error(response.status === 401 ? 'Reconnect Cloud Sync first.'
    : response.status === 400 ? 'Check your settings and browser support.'
    : response.status === 410 || response.status === 404 ? 'Subscription expired. Disable and enable again.'
    : 'Could not contact the notification service. Try again.');
  return response.json();
}

/** @param {string} token @param {string} id */
async function remove(token, id) {
  const server = request(token, 'devices/' + id, 'DELETE').then(() => true, () => false);
  const registration = await navigator.serviceWorker?.getRegistration();
  const subscription = await registration?.pushManager?.getSubscription();
  const stopped = await subscription?.unsubscribe();
  if (!await server && !stopped) throw new Error('Reconnect to finish disabling reminders.');
  if (localStorage.getItem(deviceKey) === id) {
    localStorage.removeItem(deviceKey);
    localStorage.removeItem(fingerprintKey);
  }
}

/** @param {Promise<ServiceWorkerRegistration | null>} registration */
export function initNotifications(registration) {
  function populateZones() {
    if (zone.options.length) return;
    const zones = new Set(['Europe/Oslo', Intl.DateTimeFormat().resolvedOptions().timeZone, 'UTC', ...(Intl.supportedValuesOf?.('timeZone') || [])]);
    for (const name of zones) zone.add(new Option(name, name));
  }
  let token = getToken();
  let publicKey = '';
  let busy = false;

  /** @param {(session: string) => Promise<void>} fn */
  async function run(fn) {
    if (busy || !token) return;
    busy = true;
    form.inert = true;
    button('disable').disabled = true;
    const session = token;
    try {
      await fn(session);
    } catch (error) {
      if (session === getToken()) status.textContent = error instanceof Error && error.name === 'Error'
        ? error.message : 'Unable to update notifications. Check your connection and browser permissions.';
    } finally {
      busy = false;
      form.inert = false;
      button('disable').disabled = false;
      if (session !== getToken()) refresh();
    }
  }

  function refresh() {
    if (busy) return;
    const id = localStorage.getItem(deviceKey);
    form.hidden = true;
    render({ enabled: !!id });
    if (!token) {
      render({ enabled: false });
      status.textContent = 'Connect Cloud Sync to enable reminders.';
      return;
    }
    if (!('Notification' in window && 'PushManager' in window && 'serviceWorker' in navigator)) {
      status.textContent = 'Web Push is unavailable. On iPhone or iPad, add this app to the Home Screen and open it there (iOS 16.4 or later).';
      return;
    }
    if (!panel.open && !id) return;
    void run(async session => {
      populateZones();
      status.textContent = 'Checking notification settings…';
      /** @type {Promise<null>} */
      const timeout = new Promise(resolve => setTimeout(() => resolve(null), 10000));
      const worker = await Promise.race([registration, timeout]);
      if (!worker) throw new Error('Service worker unavailable. Reload the app while online.');
      const subscription = await worker.pushManager.getSubscription();
      if (id && (!subscription || Notification.permission !== 'granted')) {
        await remove(session, id);
        render({ enabled: false });
      }
      if (Notification.permission === 'denied') throw new Error('Notifications are blocked. Allow them in your browser or device settings.');
      const config = await request(session, 'config');
      if (!config.publicKey) throw new Error('Web Push has not been configured on the server.');
      publicKey = config.publicKey;
      const device = id && subscription && Notification.permission === 'granted' ? await request(session, 'devices/' + id) : { enabled: false };
      if (device.enabled && subscription && session === getToken()) {
        // Providers may refresh an endpoint while the installed PWA is closed.
        const { endpoint, keys } = subscription.toJSON();
        const current = await fingerprint(subscription);
        if (current !== localStorage.getItem(fingerprintKey)) {
          await request(session, 'devices/' + id, 'POST', { subscription: { endpoint, keys }, preferences: device.preferences });
          localStorage.setItem(fingerprintKey, current);
        }
      }
      if (session !== getToken()) return;
      render(device);
      if (id && !device.enabled) {
        localStorage.removeItem(deviceKey);
        localStorage.removeItem(fingerprintKey);
        await subscription?.unsubscribe();
      }
      form.hidden = false;
    });
  }

  form.addEventListener('submit', event => {
    event.preventDefault();
    void run(async session => {
      const settings = preferences();
      if (Notification.permission !== 'granted' && await Notification.requestPermission() !== 'granted') {
        throw new Error('Permission was not granted. You can still log entries.');
      }
      const worker = await registration;
      if (!worker || session !== getToken()) return;
      const subscription = await worker.pushManager.getSubscription() ||
        await worker.pushManager.subscribe({ userVisibleOnly: true, applicationServerKey: publicKey });
      if (session !== getToken()) {
        await subscription.unsubscribe();
        return;
      }
      // Reuse the same ID on retry if a response was lost after the server saved it.
      const id = localStorage.getItem(deviceKey) || crypto.randomUUID();
      localStorage.setItem(deviceKey, id);
      button('disable').hidden = false;
      const { endpoint, keys } = subscription.toJSON();
      const device = await request(session, 'devices/' + id, 'POST', { subscription: { endpoint, keys }, preferences: settings });
      if (session !== getToken() || localStorage.getItem(deviceKey) !== id) return remove(session, id);
      localStorage.setItem(fingerprintKey, await fingerprint(subscription));
      render(device);
    });
  });
  button('test').onclick = () => run(async session => {
    await request(session, 'devices/' + localStorage.getItem(deviceKey) + '/test', 'POST');
    status.textContent = 'Test sent. Check your notifications.';
  });
  button('disable').onclick = () => run(async session => {
    const id = localStorage.getItem(deviceKey);
    if (id) await remove(session, id);
    render({ enabled: false });
  });
  panel.addEventListener('toggle', () => { if (panel.open && form.hidden) refresh(); });
  window.addEventListener('online', () => { if (form.hidden) refresh(); });
  function sessionChanged() {
    const previous = token;
    token = getToken();
    if (token === previous) return;
    const id = localStorage.getItem(deviceKey);
    if (previous && id) {
      localStorage.removeItem(deviceKey);
      localStorage.removeItem(fingerprintKey);
      void remove(previous, id).catch(() => {});
    }
    refresh();
  }
  window.addEventListener('sync-session-changed', sessionChanged);
  window.addEventListener('storage', sessionChanged);
  refresh();
}
