"""Opt-in Web Push. Keep endpoints, keys and payloads out of URLs and logs."""

import hashlib
import json
import logging
import os
import re
import sqlite3
from base64 import urlsafe_b64decode
from collections.abc import Callable
from typing import Any
from uuid import UUID

import requests
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat
from flask import Flask, jsonify, request
from flask_limiter import Limiter
from py_vapid import Vapid, VapidException
from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator
from pywebpush import WebPushException, webpush
from webauthn.helpers import bytes_to_base64url

from .sqlite_storage import SqliteStorage

logger = logging.getLogger(__name__)

# Only permit browser push services. A subscription is untrusted input.
ENDPOINT = (
    r"^https://(fcm\.googleapis\.com|updates\.push\.services\.mozilla\.com"
    r"|web\.push\.apple\.com|[a-z0-9-]+\.notify\.windows\.com)/[A-Za-z0-9_~%./:?=&+-]+$"
)


class Keys(BaseModel):
    model_config = ConfigDict(extra="forbid")
    auth: str = Field(pattern=r"^[A-Za-z0-9_-]{22}$")
    p256dh: str = Field(pattern=r"^B[A-Za-z0-9_-]{86}$")

    @field_validator("p256dh")
    @classmethod
    def validate_point(cls, value: str) -> str:
        ec.EllipticCurvePublicKey.from_encoded_point(
            ec.SECP256R1(), urlsafe_b64decode(value + "=")
        )
        return value


class Subscription(BaseModel):
    model_config = ConfigDict(extra="forbid")
    endpoint: str = Field(pattern=ENDPOINT, max_length=2048)
    keys: Keys


class Registration(BaseModel):
    model_config = ConfigDict(extra="forbid")
    subscription: Subscription


class PushSession(requests.Session):
    """Do not forward encrypted messages or VAPID credentials to redirects."""

    def post(self, url, data=None, json=None, **kwargs):
        return super().post(url, data=data, json=json, allow_redirects=False, **kwargs)


class Sender:
    def __init__(self, key: str, subject: str):
        if not re.fullmatch(r"[\w-]{43}", key, re.ASCII) or not re.fullmatch(
            r"mailto:[^\s@]+@[^\s@]+", subject
        ):
            raise ValueError("Invalid Web Push configuration")
        self.vapid = Vapid.from_string(key)
        self.subject = subject
        self.public_key = bytes_to_base64url(
            self.vapid.public_key.public_bytes(
                Encoding.X962, PublicFormat.UncompressedPoint
            )
        )

    def send(
        self, store: SqliteStorage, device: sqlite3.Row, message: dict, ttl: int = 900
    ) -> int:
        try:
            with PushSession() as session:
                webpush(
                    subscription_info=json.loads(device["registration"])[
                        "subscription"
                    ],
                    data=json.dumps(message),
                    vapid_private_key=self.vapid,
                    vapid_claims={"sub": self.subject},
                    requests_session=session,
                    ttl=ttl,
                    timeout=10,
                )
            return 200
        except WebPushException as error:
            if error.response is not None and error.response.status_code in (404, 410):
                store.delete_push(
                    device["device_id"], device["token_hash"], device["registration"]
                )
                return 410
        except requests.RequestException, ValueError, VapidException:
            pass
        logger.warning("Push delivery failed")
        return 502


def configured_sender() -> Sender | None:
    key = os.getenv("VAPID_PRIVATE_KEY")
    subject = os.getenv("VAPID_SUBJECT")
    if key and subject:
        try:
            return Sender(key, subject)
        except ValueError:
            logger.error("Invalid Web Push configuration")
    return None


def install_push(
    app: Flask, store: SqliteStorage, auth: Callable, limiter: Limiter
) -> None:
    sender = configured_sender()

    def session_hash() -> str:
        return hashlib.sha256(
            request.headers["Authorization"].split()[1].encode()
        ).hexdigest()

    @app.get("/push/config")
    @auth
    def push_config() -> Any:
        return jsonify(publicKey=sender.public_key if sender else None)

    @app.route("/push/devices/<uuid:device_id>", methods=["POST", "DELETE", "GET"])
    @limiter.limit("60 per minute")
    @auth
    def push_device(device_id: UUID) -> Any:
        device = str(device_id)
        digest = session_hash()
        if request.method == "DELETE":
            store.delete_push(device, digest)
            return jsonify(enabled=False)
        if request.method == "POST":
            if not sender:
                return jsonify(error="Push is not configured"), 503
            try:
                data = Registration.model_validate(request.get_json(silent=True))
            except ValidationError:
                return jsonify(error="Invalid subscription or settings"), 400
            if not store.save_push(
                device, digest, data.subscription.endpoint, data.model_dump_json()
            ):
                return jsonify(error="Device is linked to another session"), 409
        row = store.get_push(device, digest)
        if not row:
            return jsonify(enabled=False)
        return jsonify(enabled=True)

    @app.post("/push/devices/<uuid:device_id>/test")
    @limiter.limit("5 per minute")
    @auth
    def push_test(device_id: UUID) -> Any:
        if not sender:
            return jsonify(error="Push is not configured"), 503
        row = store.get_push(str(device_id), session_hash())
        if not row:
            return jsonify(error="Device not registered"), 404
        status = sender.send(store, row, {"kind": "test"}, ttl=60)
        if status != 200:
            return jsonify(error="Test could not be delivered"), status
        return jsonify(sent=True)
