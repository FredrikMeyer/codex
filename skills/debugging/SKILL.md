---
name: debugging
description: Debug bugs and performance regressions in this application, including production issues.
---

# Debugging

1. Reproduce the reported behavior and establish a focused feedback loop. For performance issues, measure a baseline.
2. When production data is needed, prefer the repository's scripts: `./fetch-app-logs.sh` for backend container logs and `./fetch-db.sh` for a consistent SQLite snapshot. Run them from the repository root; use `--help` for options. The scripts use the `droplet` SSH host. Treat logs and database snapshots as sensitive; avoid exposing private data or committing snapshots. Investigate using a copy, without modifying production data.
3. Trace the failure, test the likely causes, and fix the underlying problem.
4. Always add a regression test for each fix at a seam that exercises the reported failure. Prefer demonstrating that it fails before the fix, then run it after the fix along with relevant existing checks. If a meaningful automated test cannot be added or run, explain the blocker and do not claim the regression is covered.
5. Remove temporary diagnostics and report the cause, fix, verification, and any remaining uncertainty.
