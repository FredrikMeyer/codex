# Frontend

Offline-friendly web application for tracking daily asthma medication usage.

## Files

- `index.html` - Main application page
- `app.js` - Entry point: tab navigation, wiring the tabs to cloud sync, start-up
- `asthmaTab.js`, `ritalinTab.js`, `workTab.js` - One module per tab: its DOM wiring, entries and rendering
- `syncService.js` - Cloud sync card: connection, token and status
- `syncActions.js` - Upload and download logic across event kinds (no DOM access)
- `passkeysUi.js`, `recoveryUi.js` - Passkey, session and recovery-code UI
- `tracker.js`, `workHours.js`, `holidays.js`, `charts.js`, `csv.js`, `dates.js` - Pure helpers
- `storage.js`, `api.js`, `ui.js` - localStorage, backend requests, rendering
- `styles.css` - Application styles
- `service-worker.js` - Offline support. Every module above must be in its `ASSET_PATHS` list; `test/serviceWorker.test.js` checks this
- `manifest.webmanifest` - PWA configuration

## Features

- Track daily medication doses with a simple counter interface
- Store data locally in browser localStorage
- Works offline via service worker
- Export usage history as CSV
- Progressive Web App (installable on mobile devices)

## Development

Open `index.html` in a browser. For service worker to function, serve via HTTP:

```bash
python -m http.server 8000
```

Then visit http://localhost:8000/

## Deployment

The frontend is deployed to GitHub Pages at `/codex/` via the `pages.yml` workflow.
