"""
SQLite-backed storage for codes, asthma events, and ritalin events.

Provides thread-safe access to a single SQLite database file.
"""

import hashlib
import json
import secrets
import sqlite3
import threading
import time
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Literal, NotRequired, TypedDict

EventKind = Literal["asthma", "ritalin", "work"]

TOMBSTONE_RETENTION_DAYS = 90

_EVENT_TABLES: dict[EventKind, str] = {
    "asthma": "asthma_events",
    "ritalin": "ritalin_events",
    "work": "work_events",
}


class CodeEntry(TypedDict):
    code: str
    created_at: str
    last_login_at: NotRequired[str | None]
    token: NotRequired[str | None]
    token_generated_at: NotRequired[str | None]


class PasskeyCredential(TypedDict):
    credential_id: bytes
    code: str
    public_key: bytes
    sign_count: int
    created_at: str
    label: NotRequired[str]
    device_type: NotRequired[str | None]
    backed_up: NotRequired[bool | None]
    transports: NotRequired[list[str] | None]


def _passkey_credential_from_row(row: sqlite3.Row) -> PasskeyCredential:
    credential = PasskeyCredential(
        credential_id=row["credential_id"],
        code=row["code"],
        public_key=row["public_key"],
        sign_count=row["sign_count"],
        created_at=row["created_at"],
        label=row["label"],
    )
    if row["device_type"] is not None:
        credential["device_type"] = row["device_type"]
    if row["backed_up"] is not None:
        credential["backed_up"] = bool(row["backed_up"])
    if row["transports"] is not None:
        credential["transports"] = json.loads(row["transports"])
    return credential


class AsthmaMedicineEventData(TypedDict):
    """Input shape for inserting an asthma event."""

    id: str
    date: str
    timestamp: str
    type: str
    count: int
    preventive: NotRequired[bool]


class StoredAsthmaMedicineEvent(TypedDict):
    """Shape returned by get_events — all fields always present."""

    id: str
    date: str
    timestamp: str
    type: str
    count: int
    preventive: bool
    received_at: str


class RitalinEventData(TypedDict):
    """Input shape for inserting a ritalin event."""

    id: str
    date: str
    timestamp: str
    count: int


class StoredRitalinEvent(TypedDict):
    """Shape returned by get_ritalin_events — all fields always present."""

    id: str
    date: str
    timestamp: str
    count: int
    received_at: str


WorkEventKind = Literal["worked", "vacation", "sick"]


class WorkEventData(TypedDict):
    """Input shape for inserting a work-hours event."""

    id: str
    date: str
    timestamp: str
    kind: WorkEventKind
    hours: float


class StoredWorkEvent(TypedDict):
    """Shape returned by get_work_events — all fields always present."""

    id: str
    date: str
    timestamp: str
    kind: WorkEventKind
    hours: float
    received_at: str


class SqliteStorage:
    """
    Thread-safe SQLite storage for all application data.

    All reads and writes are serialised with a single lock to prevent
    concurrent modification. Accepts a file path or ':memory:' for testing.
    """

    def __init__(self, path: Path | str) -> None:
        self._conn = sqlite3.connect(str(path), check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        self._lock = threading.Lock()
        self._init_schema()

    def _init_schema(self) -> None:
        with self._lock:
            self._conn.executescript("""
                PRAGMA journal_mode=WAL;

                CREATE TABLE IF NOT EXISTS codes (
                    code               TEXT PRIMARY KEY,
                    created_at         TEXT NOT NULL,
                    last_login_at      TEXT,
                    token              TEXT,
                    token_generated_at TEXT
                );

                CREATE TABLE IF NOT EXISTS auth_tokens (
                    token_hash TEXT PRIMARY KEY,
                    code TEXT NOT NULL,
                    created_at TEXT NOT NULL
                );

                CREATE INDEX IF NOT EXISTS idx_auth_tokens_code ON auth_tokens(code);

                CREATE TABLE IF NOT EXISTS passkey_accounts (
                    code TEXT PRIMARY KEY,
                    user_handle BLOB NOT NULL UNIQUE
                );

                CREATE TABLE IF NOT EXISTS passkey_credentials (
                    credential_id BLOB PRIMARY KEY,
                    code TEXT NOT NULL,
                    public_key BLOB NOT NULL,
                    sign_count INTEGER NOT NULL CHECK(sign_count >= 0),
                    created_at TEXT NOT NULL
                );

                CREATE INDEX IF NOT EXISTS idx_passkey_credentials_code ON passkey_credentials(code);

                CREATE TABLE IF NOT EXISTS passkey_challenges (
                    challenge_id TEXT PRIMARY KEY,
                    challenge BLOB NOT NULL,
                    ceremony TEXT NOT NULL CHECK(ceremony IN ('registration', 'authentication')),
                    code TEXT,
                    expires_at INTEGER NOT NULL,
                    CHECK((ceremony = 'registration' AND code IS NOT NULL) OR
                          (ceremony = 'authentication' AND code IS NULL))
                );

                CREATE INDEX IF NOT EXISTS idx_passkey_challenges_expiry ON passkey_challenges(expires_at);

                CREATE TABLE IF NOT EXISTS recovery_batches_v1 (
                    batch_id TEXT PRIMARY KEY, code TEXT NOT NULL, state TEXT NOT NULL,
                    expires_at INTEGER NOT NULL
                );
                CREATE TABLE IF NOT EXISTS recovery_codes_v1 (
                    digest TEXT PRIMARY KEY, batch_id TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS recovery_verifications_v1 (
                    token_hash TEXT PRIMARY KEY, code TEXT NOT NULL, expires_at INTEGER NOT NULL
                );
                CREATE TABLE IF NOT EXISTS recovery_attempts_v1 (
                    source_hash TEXT PRIMARY KEY, window_start INTEGER NOT NULL, attempts INTEGER NOT NULL
                );
                CREATE TABLE IF NOT EXISTS recovery_verified_v1 (batch_id TEXT PRIMARY KEY);
                CREATE TABLE IF NOT EXISTS session_ids_v1 (token_hash TEXT PRIMARY KEY, session_id TEXT NOT NULL UNIQUE);
                CREATE TABLE IF NOT EXISTS revoked_tokens_v1 (token_hash TEXT PRIMARY KEY);
                CREATE TABLE IF NOT EXISTS code_signin_disabled_v1 (code TEXT PRIMARY KEY);

                CREATE TABLE IF NOT EXISTS asthma_events (
                    id          TEXT PRIMARY KEY,
                    code        TEXT NOT NULL,
                    date        TEXT NOT NULL,
                    timestamp   TEXT NOT NULL,
                    type        TEXT NOT NULL,
                    count       INTEGER NOT NULL,
                    preventive  INTEGER NOT NULL DEFAULT 0,
                    received_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS ritalin_events (
                    id          TEXT PRIMARY KEY,
                    code        TEXT NOT NULL,
                    date        TEXT NOT NULL,
                    timestamp   TEXT NOT NULL,
                    count       INTEGER NOT NULL,
                    received_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS work_events (
                    id          TEXT PRIMARY KEY,
                    code        TEXT NOT NULL,
                    date        TEXT NOT NULL,
                    timestamp   TEXT NOT NULL,
                    kind        TEXT NOT NULL CHECK(kind IN ('worked', 'vacation', 'sick')),
                    hours       REAL NOT NULL,
                    received_at TEXT NOT NULL
                );

                CREATE INDEX IF NOT EXISTS idx_work_events_code ON work_events(code);

                CREATE TABLE IF NOT EXISTS event_tombstones (
                    code       TEXT NOT NULL,
                    kind       TEXT NOT NULL,
                    id         TEXT NOT NULL,
                    deleted_at TEXT NOT NULL,
                    PRIMARY KEY (code, kind, id)
                );
            """)
            # Serialize schema upgrades across application workers.
            with self._conn:
                self._conn.execute("BEGIN IMMEDIATE")
                columns = {
                    row["name"]
                    for row in self._conn.execute(
                        "PRAGMA table_info(passkey_credentials)"
                    )
                }
                for name, sql_type in (
                    ("device_type", "TEXT"),
                    ("backed_up", "INTEGER"),
                    ("transports", "TEXT"),
                    ("label", "TEXT NOT NULL DEFAULT 'Passkey'"),
                ):
                    if name not in columns:
                        self._conn.execute(
                            f"ALTER TABLE passkey_credentials ADD COLUMN {name} {sql_type}"
                        )

    def get_codes(self) -> list[CodeEntry]:
        """Return all code entries."""
        with self._lock:
            rows = self._conn.execute("SELECT * FROM codes").fetchall()
            return [
                CodeEntry(
                    code=row["code"],
                    created_at=row["created_at"],
                    last_login_at=row["last_login_at"],
                    token=row["token"],
                    token_generated_at=row["token_generated_at"],
                )
                for row in rows
            ]

    def get_or_create_passkey_user_handle(self, code: str) -> bytes:
        """Return a stable opaque handle for an existing account across workers."""
        with self._lock, self._conn:
            self._conn.execute("BEGIN IMMEDIATE")
            if not self._conn.execute(
                "SELECT 1 FROM codes WHERE code = ?", (code,)
            ).fetchone():
                raise ValueError("Unknown code")
            row = self._conn.execute(
                "SELECT user_handle FROM passkey_accounts WHERE code = ?", (code,)
            ).fetchone()
            if row:
                return bytes(row["user_handle"])
            handle = secrets.token_bytes(32)
            self._conn.execute(
                "INSERT INTO passkey_accounts (code, user_handle) VALUES (?, ?)",
                (code, handle),
            )
            return handle

    def get_passkey_user_handle(self, code: str) -> bytes | None:
        """Return the account's existing WebAuthn user handle, if any."""
        with self._lock:
            row = self._conn.execute(
                "SELECT user_handle FROM passkey_accounts WHERE code = ?", (code,)
            ).fetchone()
            return bytes(row["user_handle"]) if row else None

    def create_passkey_challenge(
        self,
        ceremony: Literal["registration", "authentication"],
        code: str | None = None,
    ) -> tuple[str, bytes]:
        """Create a five-minute challenge, binding registration to an account."""
        if (ceremony == "registration" and not code) or (
            ceremony == "authentication" and code is not None
        ):
            raise ValueError("Invalid challenge account binding")
        if ceremony not in ("registration", "authentication"):
            raise ValueError("Invalid ceremony")
        challenge_id = secrets.token_urlsafe(32)
        challenge = secrets.token_bytes(32)
        with self._lock, self._conn:
            self._conn.execute("BEGIN IMMEDIATE")
            now = int(time.time())
            if (
                code
                and not self._conn.execute(
                    "SELECT 1 FROM codes WHERE code = ?", (code,)
                ).fetchone()
            ):
                raise ValueError("Unknown code")
            self._conn.execute(
                "DELETE FROM passkey_challenges WHERE expires_at <= ?", (now,)
            )
            self._conn.execute(
                "INSERT INTO passkey_challenges VALUES (?, ?, ?, ?, ?)",
                (challenge_id, challenge, ceremony, code, now + 300),
            )
        return challenge_id, challenge

    def consume_passkey_challenge(
        self,
        challenge_id: str,
        ceremony: Literal["registration", "authentication"],
        code: str | None = None,
    ) -> bytes | None:
        """Consume one unexpired matching challenge atomically across workers."""
        with self._lock, self._conn:
            self._conn.execute("BEGIN IMMEDIATE")
            now = int(time.time())
            row = self._conn.execute(
                "DELETE FROM passkey_challenges WHERE challenge_id = ? AND ceremony = ? AND code IS ? AND expires_at > ? RETURNING challenge",
                (challenge_id, ceremony, code, now),
            ).fetchone()
            return bytes(row["challenge"]) if row else None

    def add_passkey_credential(self, credential: PasskeyCredential) -> None:
        """Store a verified credential for an account that has a user handle.

        The caller is responsible for verifying the WebAuthn ceremony. A
        duplicate credential ID raises IntegrityError rather than changing its owner.
        """
        with self._lock, self._conn:
            self._conn.execute("BEGIN IMMEDIATE")
            if not self._conn.execute(
                "SELECT 1 FROM passkey_accounts WHERE code = ?", (credential["code"],)
            ).fetchone():
                raise ValueError("Account has no passkey user handle")
            self._conn.execute(
                """INSERT INTO passkey_credentials
                   (credential_id, code, public_key, sign_count, created_at, device_type, backed_up, transports, label)
                   VALUES (:credential_id, :code, :public_key, :sign_count, :created_at, :device_type, :backed_up, :transports, :label)""",
                {
                    **credential,
                    "device_type": credential.get("device_type"),
                    "label": credential.get("label", "Passkey"),
                    "backed_up": credential.get("backed_up"),
                    "transports": json.dumps(credential["transports"])
                    if credential.get("transports") is not None
                    else None,
                },
            )

    def update_passkey_after_authentication(
        self, credential_id: bytes, expected_count: int, new_count: int, backed_up: bool
    ) -> bool:
        """Atomically save verifier output if the stored counter is still current."""
        if (
            new_count < 0
            or (expected_count != 0 or new_count != 0)
            and new_count <= expected_count
        ):
            raise ValueError("Invalid signature counter")
        with self._lock, self._conn:
            cursor = self._conn.execute(
                "UPDATE passkey_credentials SET sign_count = ?, backed_up = ? WHERE credential_id = ? AND sign_count = ?",
                (new_count, backed_up, credential_id, expected_count),
            )
            return cursor.rowcount == 1

    def get_passkey_credential(self, credential_id: bytes) -> PasskeyCredential | None:
        """Look up a credential and its owning account by credential ID."""
        with self._lock:
            row = self._conn.execute(
                "SELECT * FROM passkey_credentials WHERE credential_id = ?",
                (credential_id,),
            ).fetchone()
            return _passkey_credential_from_row(row) if row else None

    def list_passkey_credentials(self, code: str) -> list[PasskeyCredential]:
        """List credentials belonging to one account."""
        with self._lock:
            rows = self._conn.execute(
                "SELECT * FROM passkey_credentials WHERE code = ? ORDER BY created_at, credential_id",
                (code,),
            ).fetchall()
            return [_passkey_credential_from_row(row) for row in rows]

    def rename_passkey(self, code: str, credential_id: bytes, label: str) -> bool:
        """Rename a credential only if it belongs to the account."""
        with self._lock, self._conn:
            cursor = self._conn.execute(
                "UPDATE passkey_credentials SET label = ? WHERE code = ? AND credential_id = ?",
                (label, code, credential_id),
            )
            return cursor.rowcount == 1

    def record_recovery_verification(self, code: str, token: str) -> None:
        """Record a short-lived proof from a successful passkey login."""
        digest = hashlib.sha256(token.encode()).hexdigest()
        with self._lock, self._conn:
            self._conn.execute(
                "DELETE FROM recovery_verifications_v1 WHERE expires_at <= ?",
                (int(time.time()),),
            )
            self._conn.execute(
                "INSERT INTO recovery_verifications_v1 VALUES (?, ?, ?)",
                (digest, code, int(time.time()) + 300),
            )

    def create_recovery_batch(
        self, code: str, verification_token: str
    ) -> tuple[str, list[str]] | None:
        """Consume fresh passkey proof and create a pending batch atomically."""
        now = int(time.time())
        token_hash = hashlib.sha256(verification_token.encode()).hexdigest()
        batch_id = secrets.token_urlsafe(32)
        codes = [secrets.token_hex(16) for _ in range(10)]
        with self._lock, self._conn:
            self._conn.execute("BEGIN IMMEDIATE")
            proof = self._conn.execute(
                "DELETE FROM recovery_verifications_v1 WHERE token_hash = ? AND code = ? AND expires_at > ? RETURNING code",
                (token_hash, code, now),
            ).fetchone()
            if not proof:
                return None
            self._conn.execute(
                "DELETE FROM recovery_codes_v1 WHERE batch_id IN (SELECT batch_id FROM recovery_batches_v1 WHERE state = 'pending' AND (expires_at <= ? OR code = ?))",
                (now, code),
            )
            self._conn.execute(
                "DELETE FROM recovery_batches_v1 WHERE state = 'pending' AND (expires_at <= ? OR code = ?)",
                (now, code),
            )
            self._conn.execute(
                "INSERT INTO recovery_batches_v1 VALUES (?, ?, 'pending', ?)",
                (batch_id, code, now + 1800),
            )
            self._conn.executemany(
                "INSERT INTO recovery_codes_v1 VALUES (?, ?)",
                [
                    (hashlib.sha256(value.encode()).hexdigest(), batch_id)
                    for value in codes
                ],
            )
        return batch_id, codes

    def activate_recovery_batch(self, code: str, batch_id: str) -> bool:
        """Replace the active set only if the pending set is valid and unexpired."""
        with self._lock, self._conn:
            self._conn.execute("BEGIN IMMEDIATE")
            row = self._conn.execute(
                "SELECT 1 FROM recovery_batches_v1 WHERE batch_id = ? AND code = ? AND state = 'pending' AND expires_at > ?",
                (batch_id, code, int(time.time())),
            ).fetchone()
            if row is None:
                return False
            self._conn.execute(
                "DELETE FROM recovery_codes_v1 WHERE batch_id IN (SELECT batch_id FROM recovery_batches_v1 WHERE code = ? AND state = 'active')",
                (code,),
            )
            self._conn.execute(
                "DELETE FROM recovery_verified_v1 WHERE batch_id IN (SELECT batch_id FROM recovery_batches_v1 WHERE code = ? AND state = 'active')",
                (code,),
            )
            self._conn.execute(
                "DELETE FROM recovery_batches_v1 WHERE code = ? AND state = 'active'",
                (code,),
            )
            self._conn.execute(
                "UPDATE recovery_batches_v1 SET state = 'active' WHERE batch_id = ?",
                (batch_id,),
            )
            return True

    def redeem_recovery_code(
        self, recovery_code: str, source: str
    ) -> tuple[Literal["ok", "invalid", "limited"], str | None]:
        """Rate-limit, consume an active code and issue a token in one transaction."""
        now = int(time.time())
        source_hash = hashlib.sha256(source.encode()).hexdigest()
        digest = hashlib.sha256(recovery_code.encode()).hexdigest()
        token = secrets.token_hex(32)
        token_hash = hashlib.sha256(token.encode()).hexdigest()
        with self._lock, self._conn:
            self._conn.execute("BEGIN IMMEDIATE")
            self._conn.execute(
                "DELETE FROM recovery_attempts_v1 WHERE window_start <= ?", (now - 900,)
            )
            self._conn.execute(
                "INSERT INTO recovery_attempts_v1 VALUES (?, ?, 1) ON CONFLICT(source_hash) DO UPDATE SET attempts = attempts + 1",
                (source_hash, now),
            )
            attempts = self._conn.execute(
                "SELECT attempts FROM recovery_attempts_v1 WHERE source_hash = ?",
                (source_hash,),
            ).fetchone()[0]
            if attempts > 10:
                return "limited", None
            row = self._conn.execute(
                "SELECT b.code FROM recovery_codes_v1 c JOIN recovery_batches_v1 b ON c.batch_id = b.batch_id WHERE c.digest = ? AND b.state = 'active'",
                (digest,),
            ).fetchone()
            if row is None:
                return "invalid", None
            self._conn.execute(
                "DELETE FROM recovery_codes_v1 WHERE digest = ?", (digest,)
            )
            self._conn.execute(
                "INSERT OR IGNORE INTO recovery_verified_v1 SELECT batch_id FROM recovery_batches_v1 WHERE code = ? AND state = 'active'",
                (row["code"],),
            )
            self._conn.execute(
                "INSERT INTO auth_tokens (token_hash, code, created_at) VALUES (?, ?, ?)",
                (token_hash, row["code"], datetime.now(UTC).isoformat()),
            )
            return "ok", token

    def list_sessions(self, code: str, current_token: str) -> list[dict[str, object]]:
        """List opaque identifiers for all account tokens, including legacy shared tokens."""
        current_hash = hashlib.sha256(current_token.encode()).hexdigest()
        with self._lock, self._conn:
            self._conn.execute("BEGIN IMMEDIATE")
            rows = self._conn.execute(
                "SELECT token_hash, created_at FROM auth_tokens WHERE code = ? ORDER BY created_at, token_hash",
                (code,),
            ).fetchall()
            legacy = self._conn.execute(
                "SELECT token FROM codes WHERE code = ?", (code,)
            ).fetchone()
            legacy_hash = (
                hashlib.sha256(legacy["token"].encode()).hexdigest()
                if legacy and legacy["token"]
                else None
            )
            sessions = []
            for row in rows:
                self._conn.execute(
                    "INSERT OR IGNORE INTO session_ids_v1 VALUES (?, ?)",
                    (row["token_hash"], secrets.token_urlsafe(24)),
                )
                session_id = self._conn.execute(
                    "SELECT session_id FROM session_ids_v1 WHERE token_hash = ?",
                    (row["token_hash"],),
                ).fetchone()[0]
                sessions.append(
                    {
                        "id": session_id,
                        "created_at": row["created_at"],
                        "current": row["token_hash"] == current_hash,
                        "legacy": row["token_hash"] == legacy_hash,
                    }
                )
            return sessions

    def _consume_management_proof(self, code: str, verification_token: str) -> bool:
        digest = hashlib.sha256(verification_token.encode()).hexdigest()
        return (
            self._conn.execute(
                "DELETE FROM recovery_verifications_v1 WHERE token_hash = ? AND code = ? AND expires_at > ? RETURNING code",
                (digest, code, int(time.time())),
            ).fetchone()
            is not None
        )

    def remove_passkey(
        self, code: str, credential_id: bytes, verification_token: str
    ) -> str:
        with self._lock, self._conn:
            self._conn.execute("BEGIN IMMEDIATE")
            if not self._consume_management_proof(code, verification_token):
                return "proof"
            exists = self._conn.execute(
                "SELECT 1 FROM passkey_credentials WHERE code = ? AND credential_id = ?",
                (code, credential_id),
            ).fetchone()
            if not exists:
                return "missing"
            count = self._conn.execute(
                "SELECT COUNT(*) FROM passkey_credentials WHERE code = ?", (code,)
            ).fetchone()[0]
            verified = self._conn.execute(
                "SELECT 1 FROM recovery_batches_v1 b JOIN recovery_verified_v1 v ON b.batch_id = v.batch_id JOIN recovery_codes_v1 c ON c.batch_id = b.batch_id WHERE b.code = ? AND b.state = 'active' LIMIT 1",
                (code,),
            ).fetchone()
            if count == 1 and not verified:
                return "last"
            self._conn.execute(
                "DELETE FROM passkey_credentials WHERE code = ? AND credential_id = ?",
                (code, credential_id),
            )
            return "ok"

    def revoke_session(
        self, code: str, session_id: str, verification_token: str
    ) -> str:
        with self._lock, self._conn:
            self._conn.execute("BEGIN IMMEDIATE")
            if not self._consume_management_proof(code, verification_token):
                return "proof"
            row = self._conn.execute(
                "SELECT a.token_hash FROM auth_tokens a JOIN session_ids_v1 s ON a.token_hash = s.token_hash WHERE a.code = ? AND s.session_id = ?",
                (code, session_id),
            ).fetchone()
            if not row:
                return "missing"
            self._conn.execute(
                "INSERT OR IGNORE INTO revoked_tokens_v1 VALUES (?)",
                (row["token_hash"],),
            )
            self._conn.execute(
                "DELETE FROM auth_tokens WHERE token_hash = ?", (row["token_hash"],)
            )
            self._conn.execute(
                "DELETE FROM session_ids_v1 WHERE token_hash = ?", (row["token_hash"],)
            )
            self._conn.execute(
                "DELETE FROM recovery_verifications_v1 WHERE token_hash = ?",
                (row["token_hash"],),
            )
            return "ok"

    def code_signin_enabled(self, code: str) -> bool:
        with self._lock:
            return (
                self._conn.execute(
                    "SELECT 1 FROM code_signin_disabled_v1 WHERE code = ?", (code,)
                ).fetchone()
                is None
            )

    def admin_set_code_signin(self, code: str, enabled: bool) -> str:
        """Change one account's code sign-in setting using local admin access."""
        with self._lock, self._conn:
            self._conn.execute("BEGIN IMMEDIATE")
            if not self._conn.execute(
                "SELECT 1 FROM codes WHERE code = ?", (code,)
            ).fetchone():
                return "missing"
            if enabled:
                self._conn.execute(
                    "DELETE FROM code_signin_disabled_v1 WHERE code = ?", (code,)
                )
                return "ok"
            passkey = self._conn.execute(
                "SELECT 1 FROM passkey_credentials WHERE code = ?", (code,)
            ).fetchone()
            recovery = self._conn.execute(
                "SELECT 1 FROM recovery_batches_v1 b JOIN recovery_verified_v1 v ON b.batch_id = v.batch_id JOIN recovery_codes_v1 c ON c.batch_id = b.batch_id WHERE b.code = ? AND b.state = 'active' LIMIT 1",
                (code,),
            ).fetchone()
            if not passkey or not recovery:
                return "alternatives"
            self._conn.execute(
                "INSERT OR IGNORE INTO code_signin_disabled_v1 VALUES (?)", (code,)
            )
            return "ok"

    def exchange_code_for_token(self, code: str) -> str | None:
        """Check account policy and issue a legacy-code token atomically."""
        token = secrets.token_hex(32)
        digest = hashlib.sha256(token.encode()).hexdigest()
        with self._lock, self._conn:
            self._conn.execute("BEGIN IMMEDIATE")
            if not self._conn.execute(
                "SELECT 1 FROM codes WHERE code = ? AND NOT EXISTS (SELECT 1 FROM code_signin_disabled_v1 WHERE code = ?)",
                (code, code),
            ).fetchone():
                return None
            self._conn.execute(
                "INSERT INTO auth_tokens (token_hash, code, created_at) VALUES (?, ?, ?)",
                (digest, code, datetime.now(UTC).isoformat()),
            )
            return token

    def record_login(self, code: str, at: str) -> bool:
        """Set a code's last login time; return False if the code does not exist."""
        with self._lock, self._conn:
            cursor = self._conn.execute(
                "UPDATE codes SET last_login_at = ? WHERE code = ?", (at, code)
            )
            return cursor.rowcount > 0

    def upsert_code(self, entry: CodeEntry) -> None:
        """Insert or replace a code entry."""
        with self._lock:
            self._conn.execute(
                """
                INSERT OR REPLACE INTO codes
                    (code, created_at, last_login_at, token, token_generated_at)
                VALUES
                    (:code, :created_at, :last_login_at, :token, :token_generated_at)
                """,
                {
                    "code": entry["code"],
                    "created_at": entry["created_at"],
                    "last_login_at": entry.get("last_login_at"),
                    "token": entry.get("token"),
                    "token_generated_at": entry.get("token_generated_at"),
                },
            )
            self._conn.commit()

    def insert_event(
        self, code: str, event: AsthmaMedicineEventData, received_at: str
    ) -> None:
        """Insert an asthma event, ignoring duplicates by id."""
        with self._lock:
            self._conn.execute(
                """
                INSERT OR IGNORE INTO asthma_events
                    (id, code, date, timestamp, type, count, preventive, received_at)
                VALUES
                    (:id, :code, :date, :timestamp, :type, :count, :preventive, :received_at)
                """,
                {
                    "id": event["id"],
                    "code": code,
                    "date": event["date"],
                    "timestamp": event["timestamp"],
                    "type": event["type"],
                    "count": event["count"],
                    "preventive": 1 if event.get("preventive") else 0,
                    "received_at": received_at,
                },
            )
            self._conn.commit()

    def get_events(self, code: str) -> list[StoredAsthmaMedicineEvent]:
        """Return all asthma events for a user."""
        with self._lock:
            rows = self._conn.execute(
                "SELECT * FROM asthma_events WHERE code = ?", (code,)
            ).fetchall()
            return [
                StoredAsthmaMedicineEvent(
                    id=row["id"],
                    date=row["date"],
                    timestamp=row["timestamp"],
                    type=row["type"],
                    count=row["count"],
                    preventive=bool(row["preventive"]),
                    received_at=row["received_at"],
                )
                for row in rows
            ]

    def insert_ritalin_event(
        self, code: str, event: RitalinEventData, received_at: str
    ) -> None:
        """Insert a ritalin event, ignoring duplicates by id."""
        with self._lock:
            self._conn.execute(
                """
                INSERT OR IGNORE INTO ritalin_events
                    (id, code, date, timestamp, count, received_at)
                VALUES
                    (:id, :code, :date, :timestamp, :count, :received_at)
                """,
                {
                    "id": event["id"],
                    "code": code,
                    "date": event["date"],
                    "timestamp": event["timestamp"],
                    "count": event["count"],
                    "received_at": received_at,
                },
            )
            self._conn.commit()

    def insert_work_event(
        self, code: str, event: WorkEventData, received_at: str
    ) -> None:
        """Insert a work-hours event, ignoring duplicates by id."""
        with self._lock:
            self._conn.execute(
                """
                INSERT OR IGNORE INTO work_events
                    (id, code, date, timestamp, kind, hours, received_at)
                VALUES
                    (:id, :code, :date, :timestamp, :kind, :hours, :received_at)
                """,
                {
                    "id": event["id"],
                    "code": code,
                    "date": event["date"],
                    "timestamp": event["timestamp"],
                    "kind": event["kind"],
                    "hours": event["hours"],
                    "received_at": received_at,
                },
            )
            self._conn.commit()

    def _delete_event(
        self, kind: EventKind, code: str, event_id: str, now: datetime | None
    ) -> None:
        """Hard-delete an event and write its tombstone in one transaction, purging expired tombstones."""
        now = now or datetime.now(UTC)
        cutoff = (now - timedelta(days=TOMBSTONE_RETENTION_DAYS)).isoformat()
        with self._lock:
            self._conn.execute(
                f"DELETE FROM {_EVENT_TABLES[kind]} WHERE id = ? AND code = ?",
                (event_id, code),
            )
            self._conn.execute(
                "DELETE FROM event_tombstones WHERE deleted_at < ?", (cutoff,)
            )
            self._conn.execute(
                "INSERT OR REPLACE INTO event_tombstones (code, kind, id, deleted_at) VALUES (?, ?, ?, ?)",
                (code, kind, event_id, now.isoformat()),
            )
            self._conn.commit()

    def get_tombstoned_ids(
        self, code: str, kind: EventKind, now: datetime | None = None
    ) -> list[str]:
        """Return the ids deleted within the retention period for a user and event kind."""
        cutoff = (
            (now or datetime.now(UTC)) - timedelta(days=TOMBSTONE_RETENTION_DAYS)
        ).isoformat()
        with self._lock:
            rows = self._conn.execute(
                "SELECT id FROM event_tombstones WHERE code = ? AND kind = ? AND deleted_at >= ?",
                (code, kind, cutoff),
            ).fetchall()
            return [row["id"] for row in rows]

    def delete_work_event(
        self, code: str, event_id: str, now: datetime | None = None
    ) -> None:
        """Delete a work-hours event by ID for a user and remember the deletion. No-op if not found."""
        self._delete_event("work", code, event_id, now)

    def get_work_events(self, code: str) -> list[StoredWorkEvent]:
        """Return all work-hours events for a user."""
        with self._lock:
            rows = self._conn.execute(
                "SELECT * FROM work_events WHERE code = ?", (code,)
            ).fetchall()
            return [
                StoredWorkEvent(
                    id=row["id"],
                    date=row["date"],
                    timestamp=row["timestamp"],
                    kind=row["kind"],
                    hours=row["hours"],
                    received_at=row["received_at"],
                )
                for row in rows
            ]

    def delete_event(
        self, code: str, event_id: str, now: datetime | None = None
    ) -> None:
        """Delete an asthma event by ID for a user and remember the deletion. No-op if not found."""
        self._delete_event("asthma", code, event_id, now)

    def delete_ritalin_event(
        self, code: str, event_id: str, now: datetime | None = None
    ) -> None:
        """Delete a ritalin event by ID for a user and remember the deletion. No-op if not found."""
        self._delete_event("ritalin", code, event_id, now)

    def validate_token(self, token: str) -> bool:
        """Return True if the token matches any stored code entry."""
        with self._lock:
            row = self._conn.execute(
                "SELECT 1 FROM codes WHERE token = ?", (token,)
            ).fetchone()
            return row is not None

    def add_hashed_token(self, code: str, token: str, created_at: str) -> None:
        """Store a token digest for an existing code; never persist the token itself."""
        digest = hashlib.sha256(token.encode("utf-8")).hexdigest()
        with self._lock:
            if not self._conn.execute(
                "SELECT 1 FROM codes WHERE code = ?", (code,)
            ).fetchone():
                raise ValueError("Unknown code")
            self._conn.execute(
                "INSERT INTO auth_tokens (token_hash, code, created_at) VALUES (?, ?, ?)",
                (digest, code, created_at),
            )
            self._conn.commit()

    def get_code_for_hashed_token(self, token: str) -> str | None:
        """Look up the owner of a token by its digest."""
        digest = hashlib.sha256(token.encode("utf-8")).hexdigest()
        with self._lock:
            row = self._conn.execute(
                "SELECT code FROM auth_tokens WHERE token_hash = ?", (digest,)
            ).fetchone()
            return row["code"] if row else None

    def get_code_for_token(self, token: str) -> str | None:
        """Return the code associated with a token, or None if not found."""
        with self._lock:
            digest = hashlib.sha256(token.encode()).hexdigest()
            if self._conn.execute(
                "SELECT 1 FROM revoked_tokens_v1 WHERE token_hash = ?", (digest,)
            ).fetchone():
                return None
            row = self._conn.execute(
                "SELECT code FROM codes WHERE token = ?", (token,)
            ).fetchone()
            return row["code"] if row else None

    def close(self) -> None:
        """Close the database connection."""
        self._conn.close()

    def get_ritalin_events(self, code: str) -> list[StoredRitalinEvent]:
        """Return all ritalin events for a user."""
        with self._lock:
            rows = self._conn.execute(
                "SELECT * FROM ritalin_events WHERE code = ?", (code,)
            ).fetchall()
            return [
                StoredRitalinEvent(
                    id=row["id"],
                    date=row["date"],
                    timestamp=row["timestamp"],
                    count=row["count"],
                    received_at=row["received_at"],
                )
                for row in rows
            ]
