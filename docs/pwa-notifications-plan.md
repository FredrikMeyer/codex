# PWA notification plan

**Status** — Proposed. Start with one opt-in reminder on a device of the
owner's choice. Keep all reminders off until explicitly enabled.

## First reminder

At 16:30 in Europe/Oslo, check whether today's workday is still blank.
If it is, send this notification once.

> **Did you log your hours today?**
>
> Tap to log hours or mark the day off.

Tapping opens the existing [work dialog](../frontend/workDialog.js) for
the date that triggered the reminder, even if the owner opens it tomorrow.
The owner can enter hours, choose Vacation or Sick, or cancel. Opening a
notification never writes an entry.

Use the same rules as the [Work tab](../frontend/workHours.js). Choose the
latest entry for the work date, breaking timestamp ties by ID. The edit
timestamp can fall on a different day. Any recorded hours count, even if
they fall short of the 7.5-hour target.

| At the scheduled check | Daily reminder |
| --- | --- |
| Ordinary weekday, no entry | Send once |
| Three hours logged, vacation or sick day | Skip |
| Weekend or [Norwegian public holiday](../frontend/holidays.js) | Skip |
| Entry cleared before the check | Send if the day is otherwise eligible |
| Already reminded, paused or disabled | Skip |
| Saved offline, server still sees a blank day | A reminder may arrive. Show the saved entry and pending sync on open |

## Settings and consent

Add **Notifications** beside Cloud Sync. Let the owner choose a time and
time zone, pause until a chosen date, send a test and disable reminders on
this device. Show the next scheduled check in local time. The suggested
time and zone are editable defaults.

Require a connected account for server reminders. Ask for browser permission
only after the owner selects **Enable on this device**. Explain blocked
permission or missing browser support without repeatedly prompting. On
[iOS and iPadOS 16.4 or later](https://webkit.org/blog/13878/web-push-for-web-apps-on-ios-and-ipados/),
guide the owner to add the PWA to the Home Screen and enable reminders there.
Local logging must continue to work without permission or a connection.

## Rollout

### 1. Deliver a test notification

- Use [Web Push](https://developer.mozilla.org/en-US/docs/Web/API/Push_API)
  with VAPID so a reminder can reach a closed PWA. Keep the private key
  on the server and expose only the public key to the browser.
- Use authenticated Flask endpoints to register, update, test and remove
  each device's subscription. Store its endpoint, keys and preferences in
  SQLite, scoped to the owner and the device session. Keep subscription
  details and notification contents out of logs.
- Add push and click handlers to the [service worker](../frontend/service-worker.js).
  Show a visible test notification. On tap, focus the existing app window
  or open one within the PWA scope. Increment the cache version when shipping
  frontend changes.
- Unsubscribe on disable or disconnect. Stop sending for revoked sessions
  and remove expired endpoints on HTTP 404 or 410. Reconcile subscription
  state on the next connected launch.

### 2. Schedule the daily work reminder

- Run a single scheduled backend command every few minutes. Production uses
  [two Gunicorn workers](../backend/Dockerfile), so starting a timer in
  each worker could send duplicates. Use an atomic SQLite claim per
  subscription and local work-reminder date to guard against overlapping
  runs and restarts.
- Check the configured time zone, pause state, calendar and synced work
  entries immediately before sending. Give reminders a short expiry and
  skip stale checks after downtime. Delivery time depends on the device
  and push service.
- Extend the existing `?tab=work` route with a validated date. Handle both
  an open tab and a cold start. Serve the cached app shell for offline
  navigation with query parameters. Preserve any edit already in progress.
- [Automatic sync](adr/0001-automatic-sync-with-pending-delete-queue.md)
  uploads changes, but the server cannot see unsent edits and a second
  device may have stale data. Check local entries first and recheck the
  selected day online before suggesting a new entry. If an entry now exists,
  show it for review. Never overwrite a pending local change.

### 3. Offer a quieter work schedule

Offer **Friday catch-up** as an alternative to daily reminders. On Friday
afternoon, check Monday through Friday, skipping holidays and recorded
days off. Send one summary only if gaps remain. If Friday is a holiday or
the owner is off, stay quiet. Tapping highlights the missing dates in Work.

For example, if Tuesday is blank, Thursday is Ascension Day and Friday has
three hours logged, the weekly reminder points to Tuesday alone. The daily
schedule stays quiet on Friday.

Offer a separate **month-end review** on the last working day of the month.
Combine it with any scheduled work reminder for that day. Show open dates
first and the hours balance inside the app once the month is complete.

### 4. Evaluate other reminders

| Idea | Trigger and action |
| --- | --- |
| Preventive medicine or Ritalin log | Separate opt-ins and owner-selected schedules. Ask “Would you like to review today's log?” and open the relevant tab. |
| Sync stalled | After 24 hours of pending changes, show a retry prompt on that device. Only the device can see edits that never reached the server. |
| Backup overdue | Alert once when the existing backend backup check reports a persistent problem. Clear the alert after recovery. |
| Flexitime balance | Include the balance in the weekly review if all workdays are accounted for. |
| Monthly health summary | Offer a monthly link to review the report in the app. |

Keep medication names, doses and health details off the lock screen. A missing
log cannot establish whether medication was taken. Never prompt the owner
to take a dose. Review the displayed app name before enabling health reminders,
since the [manifest](../frontend/manifest.webmanifest) itself says “Asthma Tracker”.

## Verification before rollout

- Test the decision table with a fixed clock. Compare backend dates against
  frontend holiday and workday fixtures, including Easter, daylight-saving
  changes and a week spanning two months.
- Simulate concurrent scheduler runs, restart, permission denial, expired
  subscriptions, session revocation and two devices with different settings.
- Check a notification tap with the app closed, already open, offline and
  displaying a different month. Save on another device after delivery and
  confirm that opening the reminder does not create a duplicate.
- Test real delivery on the intended installed PWA before enabling a schedule.
  Check the lock-screen text, pause and disable controls. Disable the sender
  independently if reminders misfire, leaving logging and sync available.
