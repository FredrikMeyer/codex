const CACHE = 'asthma-tracker-v62';
const ASSET_PATHS = [
  '.',
  'index.html',
  'styles.css',
  'app.js',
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
const BASE_URL = self.location.href.replace(/service-worker\\.js(?:\\?.*)?$/, '');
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
  event.respondWith(
    caches.match(event.request).then((cached) => cached || fetch(event.request))
  );
});
