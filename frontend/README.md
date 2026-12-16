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

## Notifications

Use HTTPS or localhost and connect Cloud Sync. On iPhone or iPad, open the
app from the Home Screen on iOS or iPadOS 16.4 or later. Open **Notifications**,
choose a schedule and select **Enable on this device**. Only this action asks
for permission. All schedules start off. Use **Send test** to check delivery
while the app is closed. The server needs [Web Push configuration and a
timer](../backend/README.md#optional-web-push) for scheduled delivery.

Work reminders open the original date. Friday and month-end reviews highlight
blank days. Offline edits can reach the server after a reminder is sent.
A local warning below Cloud Sync indicates changes waiting over 24 hours.
Medication reminders are log reviews only. Their wording is generic, but the
operating system may display the installed app name, **Asthma Tracker**.

**Pause until** resumes on the selected date in the chosen zone. **Disable
on this device** stops all reminders here. Other devices have separate settings.

## Development

Open `index.html` in a browser. For service worker to function, serve via HTTP:

```bash
python -m http.server 8000
```

Then visit http://localhost:8000/

## Deployment

The frontend is deployed to GitHub Pages at `/codex/` via the `pages.yml` workflow.
