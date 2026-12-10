# Agent Instructions

The owner is the sole user of this application.

For debugging bugs or performance regressions, read [skills/debugging/SKILL.md](skills/debugging/SKILL.md).

## Dependency Lockfiles

Always keep `uv.lock` changes when they result from dependency sync, test, lint, or type-check commands. Treat these lockfile updates as part of keeping the repository consistent with `pyproject.toml`, not as incidental churn to revert.

## PWA updates

When changing frontend assets, increment the cache version in `frontend/service-worker.js` so installed PWAs receive the update.

## Documentation changes

Do not open a pull request for documentation-only changes (files under `docs/`, `README.md`, `CLAUDE.md`, `AGENTS.md`). Commit them directly to `main`, and push only after the owner says it is OK. Code changes still go through a pull request.
