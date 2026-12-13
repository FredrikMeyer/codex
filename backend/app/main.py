import json
import logging
import os
import secrets
import sqlite3
import string
from collections.abc import Callable
from dataclasses import asdict
from datetime import UTC, date, datetime
from functools import wraps
from pathlib import Path
from typing import Any, Literal, cast

from dotenv import load_dotenv
from flask import Flask, jsonify, request
from flask_cors import CORS
from flask_limiter import Limiter
from flask_limiter.util import get_remote_address
from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    ValidationError,
    ValidationInfo,
    field_validator,
)
from webauthn import (
    generate_authentication_options,
    generate_registration_options,
    options_to_json,
    verify_authentication_response,
    verify_registration_response,
)
from webauthn.helpers import (
    bytes_to_base64url,
    parse_authentication_credential_json,
    parse_registration_credential_json,
)
from webauthn.helpers.exceptions import WebAuthnException
from webauthn.helpers.structs import (
    AuthenticatorSelectionCriteria,
    PublicKeyCredentialDescriptor,
    ResidentKeyRequirement,
    UserVerificationRequirement,
)
from werkzeug.middleware.proxy_fix import ProxyFix

from .backup import DEFAULT_KEEP, backup_problems
from .backup_scheduler import BackupScheduler
from .repository import CodeRepository, LogRepository
from .sqlite_storage import PasskeyCredential, SqliteStorage

logger = logging.getLogger(__name__)


class BaseEvent(BaseModel):
    """Common fields for all events."""

    model_config = ConfigDict(extra="forbid")

    id: str = Field(..., description="Client-generated UUID for deduplication")
    date: str = Field(..., description="Date in YYYY-MM-DD format")
    timestamp: str = Field(..., description="ISO 8601 datetime of the usage")

    @field_validator("date")
    @classmethod
    def validate_date_format(cls, v: str) -> str:
        """Validate date is in YYYY-MM-DD format."""
        try:
            date.fromisoformat(v)
        except ValueError as e:
            raise ValueError(f"Date must be in YYYY-MM-DD format: {e}")
        return v

    @field_validator("timestamp")
    @classmethod
    def validate_timestamp_format(cls, v: str) -> str:
        """Validate timestamp is a valid ISO 8601 datetime."""
        try:
            datetime.fromisoformat(v)
        except ValueError as e:
            raise ValueError(f"Timestamp must be a valid ISO 8601 datetime: {e}")
        return v


class AsthmaMedicineEvent(BaseEvent):
    """An asthma medicine usage event (spray or ventoline)."""

    type: str = Field(..., description="Medicine type: 'spray' or 'ventoline'")
    count: int = Field(..., ge=1, description="Number of doses (at least 1)")
    preventive: bool = Field(False, description="Whether this usage was preventive")

    @field_validator("type")
    @classmethod
    def validate_type(cls, v: str) -> str:
        """Validate type is a known medicine type."""
        if v not in ("spray", "ventoline"):
            raise ValueError("Type must be 'spray' or 'ventoline'")
        return v


class RitalinEvent(BaseEvent):
    """A Ritalin dose event."""

    count: int = Field(..., ge=1, description="Number of doses (at least 1)")


class WorkEvent(BaseEvent):
    """One day of work hours: hours worked, or a whole day of vacation or sickness."""

    kind: Literal["worked", "vacation", "sick"] = Field(
        ..., description="'worked', or a whole day off: 'vacation' or 'sick'"
    )
    hours: float = Field(..., ge=0, le=24, description="Hours worked; 0 for a day off")

    @field_validator("hours")
    @classmethod
    def validate_hours_match_kind(cls, v: float, info: ValidationInfo) -> float:
        """A worked day needs hours above 0; a day off has exactly 0."""
        kind = info.data.get("kind")
        if kind == "worked" and v <= 0:
            raise ValueError("Hours must be above 0 for a worked day")
        if kind in ("vacation", "sick") and v != 0:
            raise ValueError("Hours must be 0 for a day off")
        return v


def _event_validation_error_response(
    e: ValidationError, event: dict[str, Any], index: int
) -> tuple[Any, int]:
    first_error = e.errors()[0]
    field = first_error["loc"][0] if first_error["loc"] else "event"
    message = first_error["msg"]
    return jsonify(
        {
            "error": f"Validation error in '{field}': {message}",
            "field": field,
            "message": message,
            "index": index,
            "id": event.get("id"),
        }
    ), 400


# Storage functions moved to storage.py module


def _generate_code() -> str:
    return "".join(
        secrets.choice(string.ascii_uppercase + string.digits) for _ in range(6)
    )


def create_app(db_file: str | Path | None = None) -> Flask:
    # Load environment variables from .env file if present
    load_dotenv()

    app = Flask(__name__)

    # Configure production mode
    production_value = os.environ.get("PRODUCTION", "false").lower()
    app.config["PRODUCTION"] = production_value in ("true", "1")
    app.config["WEBAUTHN_RP_ID"] = os.environ.get("WEBAUTHN_RP_ID", "fredrikmeyer.net")
    app.config["WEBAUTHN_ORIGIN"] = os.environ.get(
        "WEBAUTHN_ORIGIN", "https://fredrikmeyer.net"
    )

    # Configure CORS
    allowed_origins = os.environ.get("ALLOWED_ORIGINS", "*")
    # Split comma-separated origins or use single origin/wildcard
    origins = (
        [origin.strip() for origin in allowed_origins.split(",")]
        if "," in allowed_origins
        else allowed_origins
    )

    # Store in config for testing
    app.config["ALLOWED_ORIGINS"] = allowed_origins

    CORS(
        app,
        origins=origins,
        supports_credentials=True,
        allow_headers=["Content-Type", "Authorization"],
        methods=["GET", "POST", "DELETE", "OPTIONS"],
    )

    # Configure proxy support for production (behind nginx)
    if app.config["PRODUCTION"]:
        app.wsgi_app = ProxyFix(
            app.wsgi_app,
            x_for=1,  # Trust X-Forwarded-For (real client IP)
            x_proto=1,  # Trust X-Forwarded-Proto (original protocol)
            x_host=1,  # Trust X-Forwarded-Host (original host)
            x_prefix=1,  # Trust X-Forwarded-Prefix (URL prefix)
        )

    # Configure rate limiting
    limiter = Limiter(
        get_remote_address,
        app=app,
        default_limits=[],  # No default limits, set per-endpoint
        storage_uri="memory://",  # In-memory storage for simplicity
    )

    # Custom error handler for rate limit exceeded
    @app.errorhandler(429)
    def ratelimit_handler(e: Any) -> tuple[Any, int]:
        response = jsonify(
            {"error": "Rate limit exceeded", "message": str(e.description)}
        )
        # Add Retry-After header (in seconds)
        # Extract the window from the description if possible, default to 60 seconds
        retry_after = 60  # Default: retry after 1 minute
        if hasattr(e, "limit"):
            limit = e.limit
            # Parse limit like "5 per 1 hour" to get window in seconds
            if hasattr(limit, "per"):
                retry_after = int(limit.per)
        response.headers["Retry-After"] = str(retry_after)
        return response, 429

    # Priority: parameter > DB_FILE env > default
    resolved_db_file = db_file or os.environ.get("DB_FILE") or "backend/data/codex.db"
    Path(resolved_db_file).parent.mkdir(parents=True, exist_ok=True)
    sqlite = SqliteStorage(resolved_db_file)

    backup_dir = os.environ.get("BACKUP_DIR")
    if backup_dir:
        scheduler = BackupScheduler(
            Path(resolved_db_file),
            Path(backup_dir),
            keep=int(os.environ.get("BACKUP_KEEP", DEFAULT_KEEP)),
        )
        scheduler.start()
        app.extensions["backup_scheduler"] = scheduler

    # Create repositories for data access
    code_repository = CodeRepository(sqlite)
    log_repository = LogRepository(sqlite)

    def require_auth() -> Callable:
        """Decorator to require token authentication."""

        def decorator(f: Callable) -> Callable:
            @wraps(f)
            def decorated_function(*args: Any, **kwargs: Any) -> Any:
                # Get Authorization header
                auth_header = request.headers.get("Authorization", "")

                # Check format: "Bearer <token>"
                if not auth_header.strip():
                    return jsonify({"error": "Authorization header required"}), 401

                parts = auth_header.strip().split()
                if len(parts) != 2 or parts[0] != "Bearer":
                    return jsonify(
                        {"error": "Invalid authorization format. Use: Bearer <token>"}
                    ), 401

                token = parts[1]

                if not token:
                    return jsonify({"error": "Token required"}), 401

                if not code_repository.validate_token(token):
                    return jsonify({"error": "Invalid token"}), 401

                # Token is valid, proceed
                return f(*args, **kwargs)

            return decorated_function

        return decorator

    @app.get("/passkeys")
    @require_auth()
    def list_passkeys() -> Any:
        if sqlite is None:
            return jsonify({"error": "Passkeys require SQLite storage"}), 503
        code = code_repository.get_code_for_token(
            request.headers["Authorization"].split()[1]
        )
        if code is None:
            return jsonify({"error": "Invalid token"}), 401
        return jsonify(
            {
                "passkeys": [
                    {
                        "id": bytes_to_base64url(item["credential_id"]),
                        "label": item.get("label", "Passkey"),
                        "created_at": item["created_at"],
                    }
                    for item in sqlite.list_passkey_credentials(code)
                ]
            }
        )

    @app.post("/passkeys/label")
    @require_auth()
    def label_passkey() -> Any:
        if sqlite is None:
            return jsonify({"error": "Passkeys require SQLite storage"}), 503
        code = code_repository.get_code_for_token(
            request.headers["Authorization"].split()[1]
        )
        if code is None:
            return jsonify({"error": "Invalid token"}), 401
        payload = request.get_json(silent=True)
        if (
            not isinstance(payload, dict)
            or not isinstance(payload.get("id"), str)
            or not isinstance(payload.get("label"), str)
        ):
            return jsonify({"error": "Passkey ID and label are required"}), 400
        label = payload["label"].strip()
        if not label or len(label) > 80:
            return jsonify({"error": "Label must be between 1 and 80 characters"}), 400
        for item in sqlite.list_passkey_credentials(code):
            if bytes_to_base64url(item["credential_id"]) == payload[
                "id"
            ] and sqlite.rename_passkey(code, item["credential_id"], label):
                return jsonify({"status": "updated"})
        return jsonify({"error": "Passkey not found"}), 404

    @app.post("/passkeys/remove")
    @limiter.limit("10 per minute")
    @require_auth()
    def remove_passkey() -> Any:
        if sqlite is None:
            return jsonify({"error": "Passkeys require SQLite storage"}), 503
        code = code_repository.get_code_for_token(
            request.headers["Authorization"].split()[1]
        )
        payload = request.get_json(silent=True)
        if code is None:
            return jsonify({"error": "Invalid token"}), 401
        if (
            not isinstance(payload, dict)
            or not isinstance(payload.get("id"), str)
            or not isinstance(payload.get("verification_token"), str)
        ):
            return jsonify({"error": "Passkey and verification required"}), 400
        for item in sqlite.list_passkey_credentials(code):
            if bytes_to_base64url(item["credential_id"]) == payload["id"]:
                result = sqlite.remove_passkey(
                    code, item["credential_id"], payload["verification_token"]
                )
                if result == "ok":
                    return jsonify({"status": "removed"})
                if result == "last":
                    return jsonify(
                        {
                            "error": "The last passkey requires a verified recovery set with unused codes"
                        }
                    ), 409
                if result == "proof":
                    return jsonify(
                        {"error": "Fresh passkey verification required"}
                    ), 403
                break
        return jsonify({"error": "Passkey not found"}), 404

    @app.get("/sessions")
    @require_auth()
    def list_sessions() -> Any:
        if sqlite is None:
            return jsonify({"error": "Sessions require SQLite storage"}), 503
        token = request.headers["Authorization"].split()[1]
        code = code_repository.get_code_for_token(token)
        if code is None:
            return jsonify({"error": "Invalid token"}), 401
        return jsonify({"sessions": sqlite.list_sessions(code, token)})

    @app.post("/sessions/revoke")
    @limiter.limit("10 per minute")
    @require_auth()
    def revoke_session() -> Any:
        if sqlite is None:
            return jsonify({"error": "Sessions require SQLite storage"}), 503
        code = code_repository.get_code_for_token(
            request.headers["Authorization"].split()[1]
        )
        payload = request.get_json(silent=True)
        if code is None:
            return jsonify({"error": "Invalid token"}), 401
        if (
            not isinstance(payload, dict)
            or not isinstance(payload.get("id"), str)
            or not isinstance(payload.get("verification_token"), str)
        ):
            return jsonify({"error": "Session and verification required"}), 400
        result = sqlite.revoke_session(
            code, payload["id"], payload["verification_token"]
        )
        if result == "ok":
            return jsonify({"status": "revoked"})
        if result == "proof":
            return jsonify({"error": "Fresh passkey verification required"}), 403
        return jsonify({"error": "Session not found"}), 404

    @app.post("/passkeys/register/options")
    @limiter.limit("10 per minute")
    @require_auth()
    def passkey_registration_options() -> Any:
        if sqlite is None:
            return jsonify({"error": "Passkeys require SQLite storage"}), 503
        token = request.headers["Authorization"].split()[1]
        code = code_repository.get_code_for_token(token)
        if code is None:
            return jsonify({"error": "Invalid token"}), 401
        handle = sqlite.get_or_create_passkey_user_handle(code)
        challenge_id, challenge = sqlite.create_passkey_challenge("registration", code)
        options = generate_registration_options(
            rp_id=app.config["WEBAUTHN_RP_ID"],
            rp_name="Medicine Tracker",
            user_name=bytes_to_base64url(handle),
            user_display_name="Medicine Tracker account",
            user_id=handle,
            challenge=challenge,
            authenticator_selection=AuthenticatorSelectionCriteria(
                resident_key=ResidentKeyRequirement.REQUIRED,
                user_verification=UserVerificationRequirement.REQUIRED,
            ),
            exclude_credentials=[
                PublicKeyCredentialDescriptor(id=entry["credential_id"])
                for entry in sqlite.list_passkey_credentials(code)
            ],
        )
        return jsonify(
            {
                "challenge_id": challenge_id,
                "options": json.loads(options_to_json(options)),
            }
        )

    @app.post("/passkeys/register/verify")
    @limiter.limit("10 per minute")
    @require_auth()
    def passkey_registration_verify() -> Any:
        if sqlite is None:
            return jsonify({"error": "Passkeys require SQLite storage"}), 503
        code = code_repository.get_code_for_token(
            request.headers["Authorization"].split()[1]
        )
        if code is None:
            return jsonify({"error": "Invalid token"}), 401
        payload = request.get_json(silent=True)
        if (
            not isinstance(payload, dict)
            or not isinstance(payload.get("challenge_id"), str)
            or not isinstance(payload.get("credential"), dict)
        ):
            return jsonify({"error": "Challenge ID and credential are required"}), 400
        label = payload.get("label", "")
        if not isinstance(label, str) or len(label.strip()) > 80:
            return jsonify({"error": "Label must be at most 80 characters"}), 400
        challenge = sqlite.consume_passkey_challenge(
            payload["challenge_id"], "registration", code
        )
        if challenge is None:
            return jsonify({"error": "Invalid or expired challenge"}), 400
        try:
            credential = parse_registration_credential_json(payload["credential"])
            result = verify_registration_response(
                credential=credential,
                expected_challenge=challenge,
                expected_rp_id=app.config["WEBAUTHN_RP_ID"],
                expected_origin=app.config["WEBAUTHN_ORIGIN"],
                require_user_verification=True,
            )
        except WebAuthnException, ValueError, TypeError, KeyError:
            return jsonify({"error": "Invalid passkey registration"}), 400
        transports = credential.response.transports
        try:
            sqlite.add_passkey_credential(
                PasskeyCredential(
                    credential_id=result.credential_id,
                    code=code,
                    public_key=result.credential_public_key,
                    sign_count=result.sign_count,
                    created_at=datetime.now(UTC).isoformat(),
                    label=label.strip() or "Passkey",
                    device_type=result.credential_device_type.value,
                    backed_up=result.credential_backed_up,
                    transports=[transport.value for transport in transports]
                    if transports is not None
                    else None,
                )
            )
        except sqlite3.IntegrityError:
            return jsonify({"error": "Passkey already registered"}), 409
        return jsonify({"status": "registered"}), 201

    @app.post("/passkeys/login/options")
    @limiter.limit("10 per minute")
    def passkey_login_options() -> Any:
        if sqlite is None:
            return jsonify({"error": "Passkeys require SQLite storage"}), 503
        challenge_id, challenge = sqlite.create_passkey_challenge("authentication")
        options = generate_authentication_options(
            rp_id=app.config["WEBAUTHN_RP_ID"],
            challenge=challenge,
            user_verification=UserVerificationRequirement.REQUIRED,
        )
        return jsonify(
            {
                "challenge_id": challenge_id,
                "options": json.loads(options_to_json(options)),
            }
        )

    @app.post("/passkeys/login/verify")
    @limiter.limit("10 per minute")
    def passkey_login_verify() -> Any:
        if sqlite is None:
            return jsonify({"error": "Passkeys require SQLite storage"}), 503
        payload = request.get_json(silent=True)
        if (
            not isinstance(payload, dict)
            or not isinstance(payload.get("challenge_id"), str)
            or not isinstance(payload.get("credential"), dict)
        ):
            return jsonify({"error": "Challenge ID and credential are required"}), 400
        challenge = sqlite.consume_passkey_challenge(
            payload["challenge_id"], "authentication"
        )
        if challenge is None:
            return jsonify({"error": "Invalid or expired challenge"}), 400
        try:
            credential = parse_authentication_credential_json(payload["credential"])
            stored = sqlite.get_passkey_credential(credential.raw_id)
            if stored is None:
                return jsonify({"error": "Invalid passkey authentication"}), 401
            handle = sqlite.get_passkey_user_handle(stored["code"])
            if handle is None or credential.response.user_handle != handle:
                return jsonify({"error": "Invalid passkey authentication"}), 401
            result = verify_authentication_response(
                credential=credential,
                expected_challenge=challenge,
                expected_rp_id=app.config["WEBAUTHN_RP_ID"],
                expected_origin=app.config["WEBAUTHN_ORIGIN"],
                credential_public_key=stored["public_key"],
                credential_current_sign_count=stored["sign_count"],
                require_user_verification=True,
            )
            if (
                stored.get("device_type") is not None
                and stored["device_type"] != result.credential_device_type.value
            ):
                return jsonify({"error": "Invalid passkey authentication"}), 401
        except WebAuthnException, ValueError, TypeError, KeyError:
            return jsonify({"error": "Invalid passkey authentication"}), 401
        if not sqlite.update_passkey_after_authentication(
            result.credential_id,
            stored["sign_count"],
            result.new_sign_count,
            result.credential_backed_up,
        ):
            return jsonify({"error": "Authentication state changed; try again"}), 409
        if payload.get("verification_only") is True:
            proof = secrets.token_hex(32)
            sqlite.record_recovery_verification(stored["code"], proof)
            response = jsonify({"token": proof})
            response.headers["Cache-Control"] = "no-store"
            return response
        token = code_repository.generate_token(stored["code"])
        if token is None:
            return jsonify({"error": "Invalid passkey authentication"}), 401
        sqlite.record_recovery_verification(stored["code"], token)
        return jsonify({"token": token})

    @app.post("/recovery-codes/batches")
    @limiter.limit("10 per minute")
    @require_auth()
    def create_recovery_codes() -> Any:
        if sqlite is None:
            return jsonify({"error": "Recovery codes require SQLite storage"}), 503
        code = code_repository.get_code_for_token(
            request.headers["Authorization"].split()[1]
        )
        if code is None:
            return jsonify({"error": "Invalid token"}), 401
        payload = request.get_json(silent=True)
        if not isinstance(payload, dict) or not isinstance(
            payload.get("verification_token"), str
        ):
            return jsonify({"error": "Passkey verification required"}), 400
        batch = sqlite.create_recovery_batch(code, payload["verification_token"])
        if batch is None:
            return jsonify({"error": "Fresh passkey verification required"}), 403
        batch_id, codes = batch
        response = jsonify({"batch_id": batch_id, "codes": codes})
        response.headers["Cache-Control"] = "no-store"
        return response, 201

    @app.post("/recovery-codes/activate")
    @limiter.limit("10 per minute")
    @require_auth()
    def activate_recovery_codes() -> Any:
        if sqlite is None:
            return jsonify({"error": "Recovery codes require SQLite storage"}), 503
        code = code_repository.get_code_for_token(
            request.headers["Authorization"].split()[1]
        )
        if code is None:
            return jsonify({"error": "Invalid token"}), 401
        payload = request.get_json(silent=True)
        if not isinstance(payload, dict) or not isinstance(
            payload.get("batch_id"), str
        ):
            return jsonify({"error": "Batch ID required"}), 400
        if not sqlite.activate_recovery_batch(code, payload["batch_id"]):
            return jsonify({"error": "Invalid or expired batch"}), 400
        return jsonify({"status": "active"})

    @app.post("/recovery-codes/redeem")
    def redeem_recovery_code() -> Any:
        if sqlite is None:
            return jsonify({"error": "Recovery codes require SQLite storage"}), 503
        payload = request.get_json(silent=True)
        value = payload.get("code") if isinstance(payload, dict) else None
        value = (
            value.strip().lower()
            if isinstance(value, str) and len(value) <= 128
            else ""
        )
        status, token = sqlite.redeem_recovery_code(value, get_remote_address())
        if status == "limited":
            return jsonify({"error": "Too many attempts. Try again later."}), 429
        if status != "ok":
            return jsonify({"error": "Invalid or already used recovery code"}), 400
        response = jsonify({"token": token})
        response.headers["Cache-Control"] = "no-store"
        return response

    @app.get("/code-signin")
    @require_auth()
    def code_signin_status() -> Any:
        if sqlite is None:
            return jsonify({"error": "Account settings require SQLite storage"}), 503
        code = code_repository.get_code_for_token(
            request.headers["Authorization"].split()[1]
        )
        if code is None:
            return jsonify({"error": "Invalid token"}), 401
        return jsonify({"enabled": sqlite.code_signin_enabled(code)})

    @app.post("/generate-code")
    @limiter.limit("5 per hour")
    def generate_code() -> Any:
        code = _generate_code()
        code_repository.create_code(code)
        return jsonify({"code": code})

    @app.post("/login")
    @limiter.limit("10 per minute")
    def login() -> Any:
        payload = request.get_json(silent=True) or {}
        code = payload.get("code")
        if not code:
            return jsonify({"error": "Code is required"}), 400

        if (
            not isinstance(code, str)
            or (sqlite is not None and not sqlite.code_signin_enabled(code))
            or not code_repository.record_login(code)
        ):
            return jsonify({"error": "Invalid code"}), 400

        return jsonify({"status": "ok"})

    @app.post("/generate-token")
    @limiter.limit("10 per minute")
    def generate_token() -> Any:
        payload = request.get_json(silent=True) or {}
        code = payload.get("code")

        if not isinstance(code, str) or not code:
            return jsonify({"error": "Code is required"}), 400

        token = (
            sqlite.exchange_code_for_token(code)
            if sqlite is not None
            else code_repository.generate_token(code)
        )

        if token is None:
            return jsonify({"error": "Invalid code"}), 400

        return jsonify({"token": token})

    @app.get("/code")
    @require_auth()
    @limiter.limit("10 per minute")
    def get_code() -> Any:
        """
        Retrieve the 6-character code for authenticated user.

        This allows logged-in users to retrieve their code for setting up
        sync on additional devices.

        Requires:
            Authorization: Bearer <token> header

        Returns:
            JSON: {"code": "ABC123"}
        """
        # Get token from Authorization header (already validated by @require_auth)
        auth_header = request.headers.get("Authorization", "")
        token = auth_header.split()[1]  # "Bearer <token>"

        code = code_repository.get_code_for_token(token)

        if not code:
            return jsonify({"error": "Code not found for this token"}), 404

        return jsonify({"code": code})

    @app.post("/events")
    @require_auth()
    @limiter.limit("100 per minute")
    def save_event() -> Any:
        """
        Save a single usage event for the authenticated user.

        Requires:
            Authorization: Bearer <token> header

        Body:
            JSON: {"event": {"id", "date", "timestamp", "type", "count", "preventive"}}

        Returns:
            JSON: {"status": "saved"}
        """
        payload = request.get_json(silent=True) or {}
        event = payload.get("event")

        if not isinstance(event, dict):
            return jsonify({"error": "'event' (object) is required"}), 400

        try:
            AsthmaMedicineEvent(**event)
        except ValidationError as e:
            first_error = e.errors()[0]
            field = first_error["loc"][0] if first_error["loc"] else "event"
            message = first_error["msg"]
            logger.warning(
                "Invalid asthma event rejected: %s (field=%s, payload=%r)",
                message,
                field,
                event,
            )
            return jsonify({"error": f"Validation error in '{field}': {message}"}), 400

        auth_header = request.headers.get("Authorization", "")
        token = auth_header.split()[1]
        code = code_repository.get_code_for_token(token)
        if not code:
            return jsonify({"error": "Invalid token"}), 401

        log_repository.save_event(code, event)
        return jsonify({"status": "saved"})

    @app.post("/events/batch")
    @require_auth()
    @limiter.limit("20 per minute")
    def save_events_batch() -> Any:
        """
        Save multiple asthma usage events in one request.

        Requires:
            Authorization: Bearer <token> header

        Body:
            JSON: {"events": [{"id", "date", "timestamp", "type", "count", "preventive"}, ...]}

        Returns:
            JSON: {"saved": N, "duplicates": M}
        """
        payload = request.get_json(silent=True) or {}
        events = payload.get("events")

        if not isinstance(events, list):
            return jsonify({"error": "'events' (array) is required"}), 400

        for index, event in enumerate(events):
            if not isinstance(event, dict):
                return jsonify(
                    {"error": "Each event must be an object", "index": index}
                ), 400
            event_data = cast(dict[str, Any], event)
            try:
                AsthmaMedicineEvent(**event_data)
            except ValidationError as e:
                first_error = e.errors()[0]
                field = first_error["loc"][0] if first_error["loc"] else "event"
                message = first_error["msg"]
                logger.warning(
                    "Invalid asthma event rejected: %s (field=%s, payload=%r)",
                    message,
                    field,
                    event_data,
                )
                return _event_validation_error_response(e, event_data, index)

        auth_header = request.headers.get("Authorization", "")
        token = auth_header.split()[1]
        code = code_repository.get_code_for_token(token)
        if not code:
            return jsonify({"error": "Invalid token"}), 401

        saved = log_repository.save_events_batch(code, events)
        return jsonify({"saved": saved, "duplicates": len(events) - saved})

    @app.get("/events")
    @require_auth()
    @limiter.limit("100 per minute")
    def get_events() -> Any:
        """
        Retrieve all usage events for the authenticated user.

        Requires:
            Authorization: Bearer <token> header

        Returns:
            JSON: {"events": [{"id", "date", "timestamp", "type", "count", "preventive", "received_at"}]}
        """
        auth_header = request.headers.get("Authorization", "")
        token = auth_header.split()[1]
        code = code_repository.get_code_for_token(token)
        if not code:
            return jsonify({"error": "Invalid token"}), 401

        return jsonify(
            {
                "events": log_repository.get_events(code),
                "deleted": log_repository.get_deleted_ids(code, "asthma"),
            }
        )

    @app.delete("/events")
    @require_auth()
    @limiter.limit("100 per minute")
    def delete_events() -> Any:
        """
        Delete asthma events by ID for the authenticated user.

        Body:
            JSON: {"ids": ["id1", "id2", ...]}

        Returns:
            JSON: {"deleted": N}
        """
        payload = request.get_json(silent=True) or {}
        ids = payload.get("ids")
        if not isinstance(ids, list):
            return jsonify({"error": "'ids' (array) is required"}), 400

        auth_header = request.headers.get("Authorization", "")
        token = auth_header.split()[1]
        code = code_repository.get_code_for_token(token)
        if not code:
            return jsonify({"error": "Invalid token"}), 401

        log_repository.delete_events(code, ids)
        return jsonify({"deleted": len(ids)})

    @app.post("/ritalin-events")
    @require_auth()
    @limiter.limit("100 per minute")
    def save_ritalin_event() -> Any:
        """
        Save a single Ritalin dose event for the authenticated user.

        Requires:
            Authorization: Bearer <token> header

        Body:
            JSON: {"event": {"id", "date", "timestamp", "count"}}

        Returns:
            JSON: {"status": "saved"}
        """
        payload = request.get_json(silent=True) or {}
        event = payload.get("event")

        if not isinstance(event, dict):
            return jsonify({"error": "'event' (object) is required"}), 400

        try:
            RitalinEvent(**event)
        except ValidationError as e:
            first_error = e.errors()[0]
            field = first_error["loc"][0] if first_error["loc"] else "event"
            message = first_error["msg"]
            logger.warning(
                "Invalid ritalin event rejected: %s (field=%s, payload=%r)",
                message,
                field,
                event,
            )
            return jsonify({"error": f"Validation error in '{field}': {message}"}), 400

        auth_header = request.headers.get("Authorization", "")
        token = auth_header.split()[1]
        code = code_repository.get_code_for_token(token)
        if not code:
            return jsonify({"error": "Invalid token"}), 401

        log_repository.save_ritalin_event(code, event)
        return jsonify({"status": "saved"})

    @app.post("/ritalin-events/batch")
    @require_auth()
    @limiter.limit("20 per minute")
    def save_ritalin_events_batch() -> Any:
        """
        Save multiple Ritalin dose events in one request.

        Requires:
            Authorization: Bearer <token> header

        Body:
            JSON: {"events": [{"id", "date", "timestamp", "count"}, ...]}

        Returns:
            JSON: {"saved": N, "duplicates": M}
        """
        payload = request.get_json(silent=True) or {}
        events = payload.get("events")

        if not isinstance(events, list):
            return jsonify({"error": "'events' (array) is required"}), 400

        for index, event in enumerate(events):
            if not isinstance(event, dict):
                return jsonify(
                    {"error": "Each event must be an object", "index": index}
                ), 400
            event_data = cast(dict[str, Any], event)
            try:
                RitalinEvent(**event_data)
            except ValidationError as e:
                first_error = e.errors()[0]
                field = first_error["loc"][0] if first_error["loc"] else "event"
                message = first_error["msg"]
                logger.warning(
                    "Invalid ritalin event rejected: %s (field=%s, payload=%r)",
                    message,
                    field,
                    event_data,
                )
                return _event_validation_error_response(e, event_data, index)

        auth_header = request.headers.get("Authorization", "")
        token = auth_header.split()[1]
        code = code_repository.get_code_for_token(token)
        if not code:
            return jsonify({"error": "Invalid token"}), 401

        saved = log_repository.save_ritalin_events_batch(code, events)
        return jsonify({"saved": saved, "duplicates": len(events) - saved})

    @app.get("/ritalin-events")
    @require_auth()
    @limiter.limit("100 per minute")
    def get_ritalin_events() -> Any:
        """
        Retrieve all Ritalin dose events for the authenticated user.

        Requires:
            Authorization: Bearer <token> header

        Returns:
            JSON: {"events": [{"id", "date", "timestamp", "count", "received_at"}]}
        """
        auth_header = request.headers.get("Authorization", "")
        token = auth_header.split()[1]
        code = code_repository.get_code_for_token(token)
        if not code:
            return jsonify({"error": "Invalid token"}), 401

        return jsonify(
            {
                "events": log_repository.get_ritalin_events(code),
                "deleted": log_repository.get_deleted_ids(code, "ritalin"),
            }
        )

    @app.delete("/ritalin-events")
    @require_auth()
    @limiter.limit("100 per minute")
    def delete_ritalin_events() -> Any:
        """
        Delete ritalin events by ID for the authenticated user.

        Body:
            JSON: {"ids": ["id1", "id2", ...]}

        Returns:
            JSON: {"deleted": N}
        """
        payload = request.get_json(silent=True) or {}
        ids = payload.get("ids")
        if not isinstance(ids, list):
            return jsonify({"error": "'ids' (array) is required"}), 400

        auth_header = request.headers.get("Authorization", "")
        token = auth_header.split()[1]
        code = code_repository.get_code_for_token(token)
        if not code:
            return jsonify({"error": "Invalid token"}), 401

        log_repository.delete_ritalin_events(code, ids)
        return jsonify({"deleted": len(ids)})

    @app.post("/work-events")
    @require_auth()
    @limiter.limit("100 per minute")
    def save_work_event() -> Any:
        """
        Save a single work-hours event for the authenticated user.

        Requires:
            Authorization: Bearer <token> header

        Body:
            JSON: {"event": {"id", "date", "timestamp", "kind", "hours"}}

        Returns:
            JSON: {"status": "saved"}
        """
        payload = request.get_json(silent=True) or {}
        event = payload.get("event")

        if not isinstance(event, dict):
            return jsonify({"error": "'event' (object) is required"}), 400

        try:
            WorkEvent(**event)
        except ValidationError as e:
            first_error = e.errors()[0]
            field = first_error["loc"][0] if first_error["loc"] else "event"
            message = first_error["msg"]
            logger.warning(
                "Invalid work event rejected: %s (field=%s, payload=%r)",
                message,
                field,
                event,
            )
            return jsonify({"error": f"Validation error in '{field}': {message}"}), 400

        auth_header = request.headers.get("Authorization", "")
        token = auth_header.split()[1]
        code = code_repository.get_code_for_token(token)
        if not code:
            return jsonify({"error": "Invalid token"}), 401

        log_repository.save_work_event(code, event)
        return jsonify({"status": "saved"})

    @app.post("/work-events/batch")
    @require_auth()
    @limiter.limit("20 per minute")
    def save_work_events_batch() -> Any:
        """
        Save multiple work-hours events in one request.

        Requires:
            Authorization: Bearer <token> header

        Body:
            JSON: {"events": [{"id", "date", "timestamp", "kind", "hours"}, ...]}

        Returns:
            JSON: {"saved": N, "duplicates": M}
        """
        payload = request.get_json(silent=True) or {}
        events = payload.get("events")

        if not isinstance(events, list):
            return jsonify({"error": "'events' (array) is required"}), 400

        for index, event in enumerate(events):
            if not isinstance(event, dict):
                return jsonify(
                    {"error": "Each event must be an object", "index": index}
                ), 400
            event_data = cast(dict[str, Any], event)
            try:
                WorkEvent(**event_data)
            except ValidationError as e:
                first_error = e.errors()[0]
                field = first_error["loc"][0] if first_error["loc"] else "event"
                message = first_error["msg"]
                logger.warning(
                    "Invalid work event rejected: %s (field=%s, payload=%r)",
                    message,
                    field,
                    event_data,
                )
                return _event_validation_error_response(e, event_data, index)

        auth_header = request.headers.get("Authorization", "")
        token = auth_header.split()[1]
        code = code_repository.get_code_for_token(token)
        if not code:
            return jsonify({"error": "Invalid token"}), 401

        saved = log_repository.save_work_events_batch(code, events)
        return jsonify({"saved": saved, "duplicates": len(events) - saved})

    @app.get("/work-events")
    @require_auth()
    @limiter.limit("100 per minute")
    def get_work_events() -> Any:
        """
        Retrieve all work-hours events for the authenticated user.

        Requires:
            Authorization: Bearer <token> header

        Returns:
            JSON: {"events": [{"id", "date", "timestamp", "kind", "hours", "received_at"}]}
        """
        auth_header = request.headers.get("Authorization", "")
        token = auth_header.split()[1]
        code = code_repository.get_code_for_token(token)
        if not code:
            return jsonify({"error": "Invalid token"}), 401

        return jsonify(
            {
                "events": log_repository.get_work_events(code),
                "deleted": log_repository.get_deleted_ids(code, "work"),
            }
        )

    @app.delete("/work-events")
    @require_auth()
    @limiter.limit("100 per minute")
    def delete_work_events() -> Any:
        """
        Delete work-hours events by ID for the authenticated user.

        Body:
            JSON: {"ids": ["id1", "id2", ...]}

        Returns:
            JSON: {"deleted": N}
        """
        payload = request.get_json(silent=True) or {}
        ids = payload.get("ids")
        if not isinstance(ids, list):
            return jsonify({"error": "'ids' (array) is required"}), 400

        auth_header = request.headers.get("Authorization", "")
        token = auth_header.split()[1]
        code = code_repository.get_code_for_token(token)
        if not code:
            return jsonify({"error": "Invalid token"}), 401

        log_repository.delete_work_events(code, ids)
        return jsonify({"deleted": len(ids)})

    @app.get("/health")
    def health() -> Any:
        """Health check endpoint for monitoring and container health checks."""
        return jsonify({"status": "ok", "version": "0.1.0"})

    @app.get("/status")
    @require_auth()
    def status() -> Any:
        """Report server-side problems the signed-in user should know about."""
        if backup_dir or app.config["PRODUCTION"]:
            problems = backup_problems(
                Path(backup_dir) if backup_dir else None, datetime.now(UTC).date()
            )
        else:
            problems = ()
        return jsonify({"ok": not problems, "problems": [asdict(p) for p in problems]})

    @app.get("/test-protected")
    @require_auth()
    def test_protected() -> Any:
        """Test endpoint to verify token authentication works."""
        return jsonify({"status": "authorized"})

    return app


app = create_app()


if __name__ == "__main__":
    app.run(debug=True, port=5000)
