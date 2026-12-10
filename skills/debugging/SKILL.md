---
name: debugging
description: Debug bugs and performance regressions in this application, including production issues.
---

# Debugging

1. Reproduce the reported behavior and establish a focused feedback loop. For performance issues, measure a baseline.
2. When production data is needed, prefer the repository's scripts: `./host-info.sh` for JSON about what is deployed (image revision, health, container and host uptime, restarts; run it first to confirm which version a report is about), `./fetch-app-logs.sh` for backend container logs and `./fetch-db.sh` for a consistent SQLite snapshot. Run them from the repository root; use `--help` for options. The scripts use the `droplet` SSH host. Treat logs and database snapshots as sensitive; avoid exposing private data or committing snapshots. Investigate using a copy, without modifying production data.
   For visual or UI problems, `./screenshots.sh` captures the app in many states (each tab empty and populated, work-day edge cases, dialogs, signed out and signed in, the server warning) at desktop and mobile sizes, into the git-ignored `backend/test_screenshots/`. `--list` shows the states, `--only NAME` picks some, and `--today YYYY-MM-DD` pins the date. Open the images and look at them. When a bug needs a state that is missing, add a scenario to `backend/tools/screenshot_states.py`. It runs locally against the working tree, so it needs no SSH access.
3. Trace the failure, test the likely causes, and fix the underlying problem.
4. Always add a regression test for each fix at a seam that exercises the reported failure. Prefer demonstrating that it fails before the fix, then run it after the fix along with relevant existing checks. If a meaningful automated test cannot be added or run, explain the blocker and do not claim the regression is covered.
5. Remove temporary diagnostics and report the cause, fix, verification, and any remaining uncertainty.
