const CACHE = 'asthma-tracker-v64';
const ASSET_PATHS = [
  '.',
  'index.html',
  'styles.css',
  'app.js',
  'notifications.js',
  'config.js',
  'tracker.js',
  'storage.js',
  'api.js',
  'backendStatus.js',
  'charts.js',
  'ui.js',
  'dates.js',
  'asthmaTab.js',
  'ritalinTab.js',
  'workTab.js',
  'csv.js',
  'editDialog.js',
  'syncService.js',
  'syncActions.js',
  'syncQueue.js',
  'recoveryUi.js',
  'passkeysUi.js',
  'report.js',
  'passkeys.js',
  'holidays.js',
  'workHours.js',
  'workDialog.js',
  'manifest.webmanifest'
];
const BASE_URL = self.registration.scope;
const ASSETS = ASSET_PATHS.map((path) => new URL(path, BASE_URL).toString());

self.addEventListener('install', (event) => {
  event.waitUntil(
    caches.open(CACHE).then((cache) => cache.addAll(ASSETS))
  );
});

self.addEventListener('activate', (event) => {
  event.waitUntil(
    caches.keys().then((keys) =>
      Promise.all(keys.filter((key) => key !== CACHE).map((k) => caches.delete(k)))
    )
  );
});

self.addEventListener('fetch', (event) => {
  if (event.request.method !== 'GET') return;
  const url = new URL(event.request.url);
  if (!url.href.startsWith(BASE_URL)) return;
  const shell = event.request.mode === 'navigate' &&
    [BASE_URL, new URL('index.html', BASE_URL).href].includes(url.origin + url.pathname);
  event.respondWith(
    caches.match(shell ? BASE_URL : event.request).then((cached) => cached || fetch(event.request))
  );
});

// Only route to known views. Never display arbitrary text or follow a URL from a push.
function notificationFor(payload) {
  const url = new URL(self.registration.scope);
  const params = url.searchParams;
  const kind = payload?.kind;
  let title = 'Notifications are on';
  let body = 'This device can receive reminders.';
  if (['day', 'week', 'month'].includes(kind)) {
    params.set('tab', 'work');
    params.set('date', payload.date);
    params.set('review', kind);
    title = kind === 'day' ? 'Did you log your hours today?'
      : kind === 'week' ? 'Ready to wrap up the week?' : 'Review this month’s hours';
    body = kind === 'day' ? 'Tap to log hours or mark the day off.'
      : payload.missing?.length ? 'Review the missing workdays.' : 'Check your balance in Work.';
  } else if (kind === 'preventive' || kind === 'ritalin' || kind === 'report') {
    title = kind === 'report' ? 'Monthly review' : 'Daily check-in';
    body = kind === 'report' ? 'Open your report options.' : 'Would you like to review today’s log?';
    params.set('tab', kind === 'ritalin' ? 'ritalin' : 'asthma');
    params.set('review', kind === 'report' ? 'report' : 'log');
  } else if (kind === 'backup') {
    title = 'Check your backup';
    body = 'Open the app to review the server status.';
    params.set('review', 'backup');
  } else {
    params.set('review', 'settings');
  }
  return { title, options: { body, tag: kind || 'test', data: url.search } };
}

self.addEventListener('push', (event) => {
  let payload;
  try { payload = event.data?.json(); } catch { /* Show a generic test notification. */ }
  const { title, options } = notificationFor(payload);
  event.waitUntil(self.registration.showNotification(title, options));
});

self.addEventListener('notificationclick', (event) => {
  event.notification.close();
  const url = new URL(self.registration.scope);
  url.search = event.notification.data;
  event.waitUntil((async () => {
    const windows = await self.clients.matchAll({ type: 'window', includeUncontrolled: true });
    const existing = windows.find(client => client.url.startsWith(BASE_URL));
    if (existing) {
      await existing.focus();
      existing.postMessage({ type: 'notification', search: url.search });
    } else {
      await self.clients.openWindow(url.href);
    }
  })());
});
