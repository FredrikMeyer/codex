# Work hours tracking — design

Status: draft, awaiting approval. Date: 2026-12-05.

## Intent and why

The user bills only the hours they work. At the end of each month they must enter their hours
into two separate timekeeping systems. They want to log one total per day in this app, and see
at a glance whether they are above or below the target of an average of 7.5 hours per working
day for the current month. At month end they need a single screen showing the whole month so
they can copy the numbers into the two systems.

## Goals

- Log one hours total per day, either typed (e.g. `7.5`) or taken from a start/stop timer.
- Month view: one row per day, with hours or the reason the day is off. Navigate between months.
- Running balance for the month: hours logged so far versus 7.5 h × working days elapsed,
  shown as e.g. `+2.5 h` / `−1.0 h`.
- Works offline and syncs across devices like the existing asthma and Ritalin trackers.

## Non-goals (for now)

- Projects, activity codes, comments, or splitting a day across several entries. The data model
  must not make adding these later impossible, but nothing for them is built now.
- Export or direct integration with the two timekeeping systems.
- Per-user configurable target or holiday calendars for other countries.

## Anti-goals

- A balance that dips every public holiday, weekend or vacation day (those must not count
  against the user).
- A timer that silently loses or double-counts time, or conflicts with a typed value.
- Disturbing the existing asthma and Ritalin sync behaviour.

## Decisions made with the user

- One hours total per day. The timer is only a convenience for filling in that day's total.
  A day never holds both a typed value and separate timer data.
- Pressing start/stop several times in a day: each run is added to that day's total. A forgotten
  timer is stopped by hand and the total can be edited afterwards.
- Day kinds: a day is either *worked* (with hours) or a *whole day off* (vacation or sick).
  Weekends and Norwegian public holidays are off automatically (computed, not a stored list).
  The user marks vacation and sick days themselves.
- Days off (weekend, public holiday, vacation, sick) are excluded from the target.
- Part days are not special: the user logs the hours actually worked (e.g. 3.75) and that day
  still counts as a full 7.5 h day against the target.
- Target is 7.5 h per working day.
- Hours only; projects and the like come later.

## Constraints from the existing project

- Offline-first PWA: vanilla JS native ES modules, no build step, state in localStorage, synced
  through the Flask backend with batch endpoints.
- Frontend is a tab bar (Asthma, Ritalin); work hours become a third tab.
- Backend events are pydantic models extending `BaseEvent` (`id`, `date`, `timestamp`), stored
  by `LogRepository`; SQLite dual-write migration is in progress (`SQLITE_MIGRATION_PLAN.md`).
- Project rules in `CLAUDE.md`: pure functions and framework-independent logic, TDD, tests
  committed with code, structural and behavioural changes in separate commits, bump the service
  worker cache version on frontend changes, Playwright screenshots of every UI state.

## Approaches considered

1. **Mirror the Ritalin pattern (chosen).** A third event type, `work-events`, one event per
   day. Editing a day replaces its event, reusing `removeEntriesOnDate` / `replaceEntry`.
   Month view, balance, holiday calculation and timer logic are pure functions in new frontend
   modules. Trade-off: a third near-copy of the sync code and of the backend endpoints.
2. **Generalise the event plumbing first, then add work hours.** Cleaner end state, but changes
   working sync code before any visible progress and is a much larger change. May follow later
   as its own refactor.
3. **Local-only first, sync later.** Fastest, but clearing browser data would lose timekeeping
   data, and sync would have to be retrofitted. Rejected.

The user chose approach 1.

## Design

### Data

One event per calendar day, latest wins:

```
{ id, date: "YYYY-MM-DD", timestamp, kind: "worked" | "vacation" | "sick", hours: number }
```

`hours` is meaningful for `worked` (0 < hours ≤ 24, in quarter-hour or finer decimals);
for `vacation` and `sick` it is 0. Saving a day removes any existing event for that date and
adds the new one. Deleting a day's event returns it to its default (empty).

Backend: `WorkEvent(BaseEvent)` pydantic model with the same validation style as the other
events, endpoints mirroring Ritalin (`POST /work-events`, `POST /work-events/batch`,
`GET /work-events`, `DELETE /work-events`), repository methods alongside the Ritalin ones, and
SQLite dual-write following the migration plan.

### Pure logic (frontend, framework-free)

- `norwegianHolidays(year)`: public holidays including the moveable ones derived from Easter.
- `isWorkingDay(date, events)`: false for weekends, public holidays, and days with a
  vacation or sick event.
- `monthSummary(events, month, today)`: per-day rows, hours total, working days elapsed
  (up to and including today, or the whole month for past months), target = 7.5 × elapsed,
  balance = total − target.
- Timer: start time stored locally so it survives reload; stop adds the elapsed time to the
  day's total.

### UI

A "Work" tab: a month header with previous/next, the balance, a start/stop button, and a day
list (date, weekday, hours or "Holiday" / "Weekend" / "Vacation" / "Sick"). Tapping a day opens
an edit dialog (hours input, mark vacation/sick, clear). Visual states to verify: empty month,
partly filled month, past month, current month with positive balance, with negative balance,
timer running, timer stopped, mobile and desktop.

## Calls made by me (not discussed with the user)

- Holidays computed in code rather than a maintained list.
- Target of 7.5 h is a constant in `config.js`, not user-editable.
- "Working days elapsed" includes today; the balance for a past month uses the whole month.
- A timer left running past midnight is credited to the day it started.
- Weekend or holiday days can still have hours logged (they then count towards the total, and
  the day is not added to the target).

- Timer: stopping adds the elapsed time to the day's existing total (typed 4 h + 2 h run = 6 h).
  The timer cannot be started on a vacation or sick day (clear the day first). A stop after
  midnight credits the start day. The running timer is local to the device; it is not synced,
  so it is invisible on other devices.
- Sync identity (revised during planning): ids are random, as for the other event types.
  Editing a day removes that date's old event (locally and, by id, in the cloud) and adds a new
  one. The existing insert-if-new-id sync and reconcile then work unchanged. If two devices
  edit the same date before syncing, two events share the date; the month summary uses the one
  with the latest `timestamp`. No tombstones are added.
- Balance: the displayed month total and the balance use the same total, including hours on
  weekends and holidays. A part day is just fewer hours against a full 7.5 h. A future month
  shows no balance.
- Vacation and sick can only be marked on working days; the weekend or holiday label always
  wins in the day row. Hours may still be logged on weekends and holidays.
- Validation: hours must be above 0 and at most 24, any decimals accepted and stored to two
  decimal places. Any date may be saved, including future dates (to plan vacation); only
  elapsed days count towards the target.

## Answered by the user (round two)

- 24 and 31 December are not special: only official public holidays are automatic days off.
  The user marks those two days as vacation by hand if they are off.
- Today counts towards the target only once it has hours logged or is marked as a day off.
  Earlier working days with neither count against the target as 0 hours, so a forgotten day
  shows up as a deficit.
- Start simple.

## Build order (my call, following "start simple")

1. Typed hours, vacation/sick marking, month view, balance, sync. This is a complete feature.
2. Timer as a separate, later step; it only fills in the same day total.

## Left to the builder

- Exact file and module names, event-type naming details, endpoint rate limits.
- Visual styling consistent with the existing tabs.
- Rounding and display format of hours.
- Step ordering, following expand–migrate–contract and TDD from `CLAUDE.md`.
