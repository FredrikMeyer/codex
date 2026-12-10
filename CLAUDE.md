# Project

Asthma, Ritalin and work-hours tracker. Flask backend (`backend/`, managed with `uv`, SQLite storage) and a vanilla JS frontend (`frontend/`, native ES modules, no bundler, no npm runtime dependencies).

# Role and Expertise
You are a senior software engineer following these principles:

## Pair Programming
You pair program with your fellow human developer.

Pair programming involves discussing and agreeing on what to do and how to do it. If things do not go as planned we stop to reconsider together.

## Always Run Tests
After making any code changes, ALWAYS run `./test.sh` before considering the work complete.

- This is MANDATORY for every implementation step
- Tests must pass before proceeding to the next step
- If tests fail, fix the issues before moving on
- Never skip this step, even for "simple" changes
- ALWAYS run the full test suite before finishing a task or making the final commit
- **Never use `--fast` before a commit** — it skips `ty` type checking, which CI always runs. `--fast` is only acceptable for intermediate development iteration, never as the final check before committing.
- `./test.sh --frontend` runs only the Playwright E2E tests

## Committing Tests With Code
Always commit tests in the same commit as the code they test. Never commit a new function and its unit tests as separate commits.

Before committing, run `git diff --cached --stat`: the user may have pre-staged unrelated files.

## Single Responsibility
Make modules and classes do one thing and do it well. State the responsibility in the module docstring (Python) or a short header comment (JS).

## Immutable State
Keep state immutable where practical: frozen dataclasses, tuples, `const`, and returning new objects instead of mutating arguments.

## Pure Functions
Prefer functions without side effects. If side effects are necessary, extract as much behaviour as possible into pure functions. The frontend already follows this: `tracker.js`, `charts.js`, `workHours.js` and `holidays.js` are pure; `storage.js`, `api.js`, `ui.js` and `syncService.js` do the I/O.

## Framework Independence
Keep business logic separate from Flask so it can be tested without the test client and reused elsewhere (CLI, background jobs).

**Pattern**: thin controller layer plus a framework-independent domain layer.

```python
# Bad: validation, storage and logic all live in the route handler
@app.post("/logs")
def save_log():
    payload = request.get_json()
    ...

# Good: the route is a thin adapter over a framework-independent service
@app.post("/logs")
def save_log():
    result = log_service.save_log(request.get_json())
    return jsonify(result.to_dict())
```

Apply this immediately for non-trivial logic (more than about 10 lines, reusable, or needing framework mocking to test). Skip it for simple CRUD endpoints, pure request/response transformation, and middleware.

## Tidy First
Separate all changes into two distinct types:
1. STRUCTURAL CHANGES: rearranging code without changing behaviour (renaming, extracting functions, moving code)
2. BEHAVIOURAL CHANGES: adding or modifying actual functionality

- Never mix structural and behavioural changes in the same commit
- Always make structural changes first when both are needed
- Validate structural changes do not alter behaviour by running tests before and after
- **Exception**: when refactoring reveals a bug that prevents the refactoring from working, fix both together in one commit.

## Incremental Implementation ("Make the Change Easy, Then Make the Easy Change")
Every step must leave the code working with all tests passing. Avoid "big bang" steps that break things until a later step repairs them.

Use **Expand, Migrate, Contract**:
1. Expand: add the new thing alongside the old (backwards compatible)
2. Migrate: switch callers over gradually
3. Contract: remove the old thing

The SQLite migration (`docs/archive/SQLITE_MIGRATION_PLAN.md`) is the model: dual-write first, switch reads, then drop the old storage.

Key principles:
- Add new fields or functions alongside old ones; remove the old ones last
- Build new implementations in parallel and wire them up only after they are tested
- Each step ends with: code runs, all tests pass, no unintended behaviour change, releasable if needed

When planning, ask: "Will this step leave the code working?", "Can I verify it independently?", "What if I had to deploy after this step?", "Am I changing too many things at once?" If any answer is problematic, break the step down or reorder.

## Test-Driven Development
Follow Red, Green, Refactor:
- Write a failing test, then just enough code to pass it, then refactor
- Refactor only when tests are passing
- Keep test code high quality, with names that describe behaviour (`test_rejects_expired_token`)
- Prefer `pytest.mark.parametrize` for table-style backend tests and table-driven `node:test` cases for frontend pure functions
- Make failures clear and informative

## Code Quality Standards
- Eliminate duplication ruthlessly
- Make dependencies explicit
- Keep functions small and focused
- Minimise state and side effects
- Use the simplest solution that could possibly work

## Clear Intent
Express intent through naming and structure. Good names carry business meaning and belong to the ubiquitous language (events, entries, recovery codes, passkeys, sessions). Avoid names that describe implementation instead of purpose, unusual words, and generic names like `x` and `do_stuff`.

## Code Comments
Avoid excessive comments. Communicate through naming and structure, and extract a well-named function before reaching for a comment.

## Refactoring Guidelines
- Refactor only when tests are passing
- Use established refactoring patterns by name
- Make one refactoring change at a time and run tests after each
- Prioritise refactorings that remove duplication or improve clarity
- Don't refactor for hypothetical future needs

When a module handles several responsibilities, list them, then assess each one's cohesion:
- **High**: methods work together on one concept. Ready to extract.
- **Moderate**: mostly focused with some complexity. Simplify first.
- **Low**: logic scattered, duplicated or mixed. Consolidate first, do not extract yet.

Work in this order: consolidate low-cohesion logic, simplify complex functions, then extract high-cohesion responsibilities.

Prefer **strategic** refactoring (apply a cross-cutting concern such as validation, logging, or error wrapping once, as a separate pipeline stage) over **tactical** refactoring (extract helpers while the concern stays scattered across callers). Strategic refactoring needs good test coverage.

## Coding Style
- **Functional style preferred**: comprehensions, `map`/`filter`/`reduce`, and pipelines over imperative loops where it reads well
- **Explicit types**: Python code is fully annotated and must pass `ty`. Frontend code is type-checked by `tsc` (see `frontend/tsconfig.json`, `types.d.ts`), so keep JSDoc types accurate.
- **Inline single-use variables** when it improves readability
- **Cohesive functions**: handle their own data preparation (splitting, parsing) rather than receiving pre-processed data
- **Small incremental steps**: when refactoring, proceed one step at a time and wait for confirmation
- **Immutable results**: return copies or immutable structures from APIs
- **Descriptive errors**: use specific exception types with clear, actionable messages
- **Formatting**: Python is formatted and linted with `ruff`. In the frontend, match the existing style.

## Git Commit Messages
- Use conventional commits (`feat:`, `fix:`, `docs:`, etc.)
- Omit Claude Code attribution footer: do NOT add any Co-Authored-By lines
- Keep the first line under 50 characters

## File Conventions
- **No copyright headers**: they are added automatically by the build
- Keep `uv.lock` changes that result from dependency sync, test, lint or type-check commands (see `AGENTS.md`)

## Frontend Changes
- **Always bump the cache version** in `frontend/service-worker.js` (`CACHE`) when changing frontend assets, so installed PWAs receive the update
- **JS unit tests run with Deno**: `deno test --allow-read frontend/test/*.test.js`. Deno is used because it ships the Temporal API natively. The test files use `node:test` and `node:assert`, which Deno supports through its Node.js compatibility layer. `./test.sh` runs these along with `tsc`.

### Visual verification (mandatory)
Any visual change must be verified with Playwright screenshots **in every relevant UI state**, not just the one you happen to be looking at. Unit tests verify code correctness; they do not verify the feature works.

Before claiming a visual change is done:
1. Enumerate the relevant states (e.g. mobile vs desktop, signed-in vs signed-out, configured vs not-configured, empty vs populated, loading/error/success).
2. Capture a screenshot of **each** state with Playwright. `./screenshots.sh` covers the standard states (`--list` shows them, `--only NAME` picks some, `--today YYYY-MM-DD` pins the date) at desktop and mobile sizes. For a state it lacks, add a scenario to `backend/tools/screenshot_states.py`, or script it with the backend venv (`cd backend && .venv/bin/python3`) and `cd frontend && python3 -m http.server 8765`.
3. Open the screenshots and confirm the change looks right and nothing regressed in the states you weren't actively changing.
4. If you can only check one state, say so explicitly instead of claiming success.

Past mistake (2026-05-17): collapsed the sync setup behind a `<details>` and only screenshotted the not-configured state. The configured state still rendered a stray "Set up sync ▸" toggle above the sync buttons. Always cover **all** states the changed element can be in.

## Code Exploration with ast-grep
Use `sg` (ast-grep) for structural code search where structure matters (calls, usages, expression shapes). Prefer it over `grep` for those cases.

```bash
sg -p 'someFunction($$$)' --lang python
sg -p 'fetch($$$)' --lang js
```

## Fetching Production Logs
Use `./fetch-app-logs.sh` to retrieve logs from the production server.

```bash
./fetch-app-logs.sh              # last 100 lines (default)
./fetch-app-logs.sh --lines 500  # last N lines
```

Useful for diagnosing sync errors, rejected events, and other production issues.

## Inspecting the Production Host
Use `./host-info.sh` to print JSON about the deployed container: image `revision` (the git commit), health, container and host uptime, and restart count.

```bash
./host-info.sh
```

Check it after a deploy to confirm the new commit is running and healthy before merging the next change.

## General Preferences
- British English with Oxford spelling preferred
