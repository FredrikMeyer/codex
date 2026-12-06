# Passkey management and recovery plan

Goal: let users manage multiple passkeys and recover access without relying on the six-character code. Keep existing sessions and local data working throughout the rollout. The chosen recovery method is a set of single-use recovery codes.

## User experience

- A connected user can see their passkeys, assign a recognizable name, add another, and remove one. Show the date added; do not pretend to know the device name or last-use date unless that information was actually recorded.
- Before removing a passkey, explain that devices already signed in remain signed in. Prevent removal of the last passkey unless a verified recovery option exists; keep the existing six-character sign-in available during the transition.
- Offer a set of recovery codes to a connected user. Show them once, make them easy to copy or save, and explain that each works once and anyone who obtains one can access the account. Do not put them in logs, URLs, analytics, or browser storage.
- On a new device, a recovery screen accepts a recovery code and issues a normal device token. The user can then register a new passkey. If the user loses all passkeys, recovery codes, and connected devices, access cannot be recovered automatically; state this clearly.
- A recovery code is independent of the existing six-character code. Use a sufficiently long random secret whose digest can identify the account, so recovery does not require asking for or exposing the old code.

## Ordered implementation

1. **Passkey list and labels (implemented).** Optional user-supplied labels, an authenticated account-scoped list and rename endpoints, and a PWA list and add action are in place. Existing credentials receive the default “Passkey” without changing their public keys or IDs. Tests cover ownership and restart behavior.
2. **Recovery storage and issuance (implemented).** A fresh passkey sign-in is required for both initial enrollment and replacement; users without a passkey must register one first. Ten random codes are shown once and only their digests are stored. Pending batches expire after 30 minutes, and confirmation atomically replaces any active batch.
3. **Recovery redemption (implemented).** A recovery code is consumed and a hashed device token is created atomically. Attempts are limited per source in SQLite across workers and restarts. If the response is lost after consumption, retry with another saved code.
4. **Removal and session controls (implemented).** Passkey removal and session revocation require fresh passkey verification. Removing the final passkey requires a recovery code from the current set to have been redeemed since this safeguard was deployed, with at least one code still unused. Sessions use opaque IDs and show creation date and current-session status; device names are unknown, and a token may be shared across devices. Revocations persist across restarts and legacy-token migration. Verification-only ceremonies do not create additional sessions.
5. **PWA flows.** Add screens for managing passkeys, saving and confirming recovery codes, and redeeming a code on a new device. Preserve local entries and existing credentials on cancellation, offline errors, or failed recovery. Keep an explicit way to return to existing code sign-in during migration. Increment the service-worker cache version and include any new assets.
6. **Tests and rehearsal.** Cover account isolation, wrong and reused codes, cross-worker redemption races, batch replacement and interrupted enrollment, old and new sessions, last-passkey safeguards, restart, offline behavior, and no leakage of recovery secrets. Use browser automation and actual installed PWAs. Rehearse migrations and recovery on copies of server data, with an up-to-date backup and a rollback plan that preserves credentials and tokens issued after rollout.
7. **Transition from six-character sign-in (opt-in implemented).** A signed-in user may disable code sign-in for their own account after fresh passkey verification and a recorded recovery-code test, leaving at least one unused code. Existing sessions and other accounts are unaffected. The six-character code remains the internal account association and `/code` remains available to authenticated older clients, but `/login` and `/generate-token` reject it once disabled. No accounts are transitioned automatically; inactive users retain code sign-in.

The bearer-token store does not track a user-facing device name; a session can represent multiple devices. The general in-memory rate limiter is per worker and resets on restart; recovery redemption has a separate persistent limit. For accounts that have not opted out, six-character code exchange remains a path into the account.

Do not roll back to an application version that ignores revocation records or code-sign-in settings: it could accept revoked tokens or re-enable code sign-in. Rollback must retain both protections and current SQLite data.
