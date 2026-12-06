# Passkey management and recovery plan

Goal: let users manage multiple passkeys and recover access without relying on the six-character code. Keep existing sessions and local data working throughout the rollout. The chosen recovery method is a set of single-use recovery codes.

## User experience

- A connected user can see their passkeys, assign a recognizable name, add another, and remove one. Show the date added; do not pretend to know the device name or last-use date unless that information was actually recorded.
- Before removing a passkey, explain that devices already signed in remain signed in. Prevent removal of the last passkey unless a verified recovery option exists.
- Offer a set of recovery codes to a connected user. Show them once, make them easy to copy or save, and explain that each works once and anyone who obtains one can access the account. Do not put them in logs, URLs, analytics, or browser storage.
- On a new device, a recovery screen accepts a recovery code and issues a normal device token. The user can then register a new passkey. If all passkeys, recovery codes, and connected devices are lost, access cannot be recovered automatically; the administrator has database access for manual recovery.
- A recovery code is independent of the existing six-character code. Use a sufficiently long random secret whose digest can identify the account, so recovery does not require asking for or exposing the old code.

## Ordered implementation

1. **Passkey list and labels (implemented).** Optional user-supplied labels, an authenticated account-scoped list and rename endpoints, and a PWA list and add action are in place. Existing credentials receive the default “Passkey” without changing their public keys or IDs. Tests cover ownership and restart behavior.
2. **Recovery storage and issuance (implemented).** A fresh passkey sign-in is required for both initial enrollment and replacement; users without a passkey must register one first. Ten random codes are shown once and only their digests are stored. Pending batches expire after 30 minutes, and confirmation atomically replaces any active batch.
3. **Recovery redemption (implemented).** A recovery code is consumed and a hashed device token is created atomically. Attempts are limited per source in SQLite across workers and restarts. If the response is lost after consumption, retry with another saved code.
4. **Removal and session controls (implemented).** Passkey removal and session revocation require fresh passkey verification. Removing the final passkey requires a recovery code from the current set to have been redeemed since this safeguard was deployed, with at least one code still unused. Sessions use opaque IDs and show creation date and current-session status; device names are unknown, and a token may be shared across devices. Revocations persist across restarts and legacy-token migration. Verification-only ceremonies do not create additional sessions.
5. **PWA flows (implemented).** The app supports passkey management, recovery-code enrollment and redemption, and session revocation. Cancellation, failed sign-in and offline errors preserve local data and existing credentials. Code sign-in remains in the setup screen for accounts where it is enabled.
6. **Tests and rehearsal (partially complete).** Automated tests cover ceremonies, account isolation, single-use recovery, concurrent redemption and passkey removal, batch replacement, sessions and restart behavior. Browser automation covers the main passkey and recovery flow, and the owner has tested recovery sign-in. Additional installed-device testing and migration/rollback rehearsal on copies of production data remain optional follow-up work; they have not been completed as part of this rollout.
7. **Transition from six-character sign-in (administrator-controlled).** The owner is the only user and has disabled code sign-in for the account. An administrator with access to the SQLite database may change the setting with `python -m app.code_signin_admin disable --db /path/to/codex.db` or the corresponding `enable` command. The tool prompts privately for the account code. Disabling requires a passkey and a recorded recovery-code test with at least one unused code; enabling restores access to anyone who knows the code. Existing sessions are unaffected. `/code` remains available to authenticated older clients, but `/login` and `/generate-token` reject the code once disabled.

The bearer-token store does not track a user-facing device name; a session can represent multiple devices. The general in-memory rate limiter is per worker and resets on restart; recovery redemption has a separate persistent limit.

Do not roll back to an application version that ignores revocation records or code-sign-in settings: it could accept revoked tokens or re-enable code sign-in. Rollback must retain both protections and current SQLite data.
