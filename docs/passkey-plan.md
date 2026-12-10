# Passkey rollout

Passkey registration and sign-in, recovery codes, passkey management, and session revocation are implemented. The owner is the only user and has confirmed recovery-code sign-in works. Code-based sign-in has been disabled for the owner's account; an administrator can re-enable it. See [passkey management and recovery](archive/passkey-management-recovery-plan.md) for implementation details and [backend administration](../backend/README.md#administer-six-character-code-sign-in) for the commands.

## Current design

- WebAuthn runs at the frontend origin. The production PWA is at `https://fredrikmeyer.net/codex/`, with API at `https://asthma.fredrikmeyer.net`; the relying-party ID is `fredrikmeyer.net`. Local development can set `WEBAUTHN_RP_ID=localhost` and `WEBAUTHN_ORIGIN` to the exact frontend origin. A future frontend domain change affects existing passkeys.
- SQLite stores opaque account handles, credentials, single-use challenges, recovery-code digests and hashed bearer tokens. Passkey and recovery sign-in issue additional tokens without invalidating existing sessions. Passkey registration and login require SQLite; JSON-only mode does not support them.
- The six-character code remains an internal data association. The administrator can disable or re-enable its use for sign-in per account without changing existing sessions.
- Authentication and registration require a network connection; existing local logging remains available offline. Failed or cancelled sign-in must not erase local data or an existing session.

## Remaining work

- Optionally test installed PWAs on additional devices and platforms. Browser automation covers passkey and recovery flows, and the owner has tested recovery; this does not establish coverage on every device.
- Rehearse migration and rollback on copies of production data. Keep a current backup and preserve events, credentials, tokens, revocations and code-sign-in settings created after any backup. Do not roll back to a version that ignores revocations or code-sign-in settings.
- Check whether plaintext legacy tokens remain in the production stores before deciding whether to use the existing cleanup command. The compatibility paths and internal code association remain in place; removing them requires a separate migration.
- Define a migration strategy before changing the production frontend origin or relying-party ID.
