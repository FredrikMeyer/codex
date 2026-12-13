"""Passkey login tests using real ECDSA signatures."""

import base64
import hashlib
import json
import sqlite3
from pathlib import Path

import cbor2
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import ec

from app.main import create_app
from app.sqlite_storage import PasskeyCredential, SqliteStorage


def b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def assertion(
    options: dict,
    key: ec.EllipticCurvePrivateKey,
    handle: bytes,
    *,
    origin: str = "https://fredrikmeyer.net",
    counter: int = 1,
    flags: int = 5,
) -> dict:
    client_data = json.dumps(
        {"type": "webauthn.get", "challenge": options["challenge"], "origin": origin}
    ).encode()
    auth_data = (
        hashlib.sha256(b"fredrikmeyer.net").digest()
        + bytes([flags])
        + counter.to_bytes(4, "big")
    )
    signature = key.sign(
        auth_data + hashlib.sha256(client_data).digest(), ec.ECDSA(hashes.SHA256())
    )
    return {
        "id": b64(b"credential"),
        "rawId": b64(b"credential"),
        "type": "public-key",
        "response": {
            "clientDataJSON": b64(client_data),
            "authenticatorData": b64(auth_data),
            "signature": b64(signature),
            "userHandle": b64(handle),
        },
    }


def test_passkey_login_issues_new_token_and_rejects_replay(tmp_path: Path) -> None:
    db = tmp_path / "data.db"
    app = create_app(db)
    key = ec.generate_private_key(ec.SECP256R1())
    public = key.public_key().public_numbers()
    cose = cbor2.dumps(
        {
            1: 2,
            3: -7,
            -1: 1,
            -2: public.x.to_bytes(32, "big"),
            -3: public.y.to_bytes(32, "big"),
        }
    )
    with app.test_client() as client:
        code = client.post("/generate-code").get_json()["code"]
        old = client.post("/generate-token", json={"code": code}).get_json()["token"]
        storage = SqliteStorage(db)
        handle = storage.get_or_create_passkey_user_handle(code)
        storage.add_passkey_credential(
            PasskeyCredential(
                credential_id=b"credential",
                code=code,
                public_key=cose,
                sign_count=0,
                created_at="2026-01-01",
                device_type="single_device",
                backed_up=False,
            )
        )
        storage.close()
        options = client.post("/passkeys/login/options").get_json()
        payload = {
            "challenge_id": options["challenge_id"],
            "credential": assertion(options["options"], key, handle),
        }
        response = client.post("/passkeys/login/verify", json=payload)
        assert response.status_code == 200
        token = response.get_json()["token"]
        assert token != old
        for value in (old, token):
            assert (
                client.get(
                    "/code", headers={"Authorization": f"Bearer {value}"}
                ).get_json()["code"]
                == code
            )
        assert client.post("/passkeys/login/verify", json=payload).status_code == 400
        assert all(
            token.encode() not in path.read_bytes() for path in tmp_path.iterdir()
        )
        with sqlite3.connect(db) as connection:
            assert (
                connection.execute(
                    "SELECT COUNT(*) FROM auth_tokens WHERE token_hash = ?", (token,)
                ).fetchone()[0]
                == 0
            )

        for variant in (
            "origin",
            "signature",
            "user_handle",
            "user_verification",
            "counter",
            "credential_id",
        ):
            options = client.post("/passkeys/login/options").get_json()
            bad_key = (
                ec.generate_private_key(ec.SECP256R1())
                if variant == "signature"
                else key
            )
            bad_handle = b"incorrect" if variant == "user_handle" else handle
            origin = (
                "https://evil.example"
                if variant == "origin"
                else "https://fredrikmeyer.net"
            )
            flags = 1 if variant == "user_verification" else 5
            bad = assertion(
                options["options"], bad_key, bad_handle, origin=origin, flags=flags
            )
            if variant == "credential_id":
                bad["id"] = bad["rawId"] = b64(b"unknown")
            assert (
                client.post(
                    "/passkeys/login/verify",
                    json={"challenge_id": options["challenge_id"], "credential": bad},
                ).status_code
                == 401
            )

    restarted = create_app(db)
    with restarted.test_client() as client:
        for value in (old, token):
            assert (
                client.get(
                    "/code", headers={"Authorization": f"Bearer {value}"}
                ).get_json()["code"]
                == code
            )
        options = client.post("/passkeys/login/options").get_json()
        payload = {
            "challenge_id": options["challenge_id"],
            "credential": assertion(options["options"], key, handle, counter=2),
        }
        assert client.post("/passkeys/login/verify", json=payload).status_code == 200


def test_recovery_enrollment_requires_fresh_account_passkey_and_preserves_active_set(
    tmp_path: Path,
) -> None:
    db = tmp_path / "data.db"
    app = create_app(db)
    key = ec.generate_private_key(ec.SECP256R1())
    public = key.public_key().public_numbers()
    cose = cbor2.dumps(
        {
            1: 2,
            3: -7,
            -1: 1,
            -2: public.x.to_bytes(32, "big"),
            -3: public.y.to_bytes(32, "big"),
        }
    )
    with app.test_client() as client:
        code = client.post("/generate-code").get_json()["code"]
        other = client.post("/generate-code").get_json()["code"]
        token = client.post("/generate-token", json={"code": code}).get_json()["token"]
        other_token = client.post("/generate-token", json={"code": other}).get_json()[
            "token"
        ]
        headers = {"Authorization": f"Bearer {token}"}
        other_headers = {"Authorization": f"Bearer {other_token}"}
        storage = SqliteStorage(db)
        handle = storage.get_or_create_passkey_user_handle(code)
        storage.add_passkey_credential(
            PasskeyCredential(
                credential_id=b"credential",
                code=code,
                public_key=cose,
                sign_count=0,
                created_at="2026-01-01",
            )
        )
        storage.close()

        def verify(counter: int) -> str:
            options = client.post("/passkeys/login/options").get_json()
            result = client.post(
                "/passkeys/login/verify",
                json={
                    "challenge_id": options["challenge_id"],
                    "credential": assertion(
                        options["options"], key, handle, counter=counter
                    ),
                    "verification_only": True,
                },
            )
            assert result.status_code == 200
            assert (
                client.get(
                    "/code",
                    headers={"Authorization": f"Bearer {result.get_json()['token']}"},
                ).status_code
                == 401
            )
            return result.get_json()["token"]

        assert (
            client.post(
                "/recovery-codes/batches",
                headers=headers,
                json={"verification_token": token},
            ).status_code
            == 403
        )
        proof = verify(1)
        assert (
            client.post(
                "/recovery-codes/batches",
                headers=other_headers,
                json={"verification_token": proof},
            ).status_code
            == 403
        )
        response = client.post(
            "/recovery-codes/batches",
            headers=headers,
            json={"verification_token": proof},
        )
        assert (
            response.status_code == 201
            and response.headers["Cache-Control"] == "no-store"
        )
        batch = response.get_json()
        assert len(batch["codes"]) == len(set(batch["codes"])) == 10
        assert (
            client.post(
                "/recovery-codes/batches",
                headers=headers,
                json={"verification_token": proof},
            ).status_code
            == 403
        )
        assert (
            client.post(
                "/recovery-codes/activate",
                headers=other_headers,
                json={"batch_id": batch["batch_id"]},
            ).status_code
            == 400
        )
        assert (
            client.post(
                "/recovery-codes/activate",
                headers=headers,
                json={"batch_id": batch["batch_id"]},
            ).status_code
            == 200
        )
        next_batch = client.post(
            "/recovery-codes/batches",
            headers=headers,
            json={"verification_token": verify(2)},
        ).get_json()
        with sqlite3.connect(db) as conn:
            assert conn.execute(
                "SELECT state FROM recovery_batches_v1 WHERE batch_id = ?",
                (batch["batch_id"],),
            ).fetchone() == ("active",)
            assert all(
                conn.execute(
                    "SELECT 1 FROM recovery_codes_v1 WHERE digest = ?", (value,)
                ).fetchone()
                is None
                for value in batch["codes"]
            )
            conn.execute(
                "UPDATE recovery_batches_v1 SET expires_at = 0 WHERE batch_id = ?",
                (next_batch["batch_id"],),
            )
        assert (
            client.post(
                "/recovery-codes/activate",
                headers=headers,
                json={"batch_id": next_batch["batch_id"]},
            ).status_code
            == 400
        )
        with sqlite3.connect(db) as conn:
            assert conn.execute(
                "SELECT state FROM recovery_batches_v1 WHERE batch_id = ?",
                (batch["batch_id"],),
            ).fetchone() == ("active",)
        replacement = client.post(
            "/recovery-codes/batches",
            headers=headers,
            json={"verification_token": verify(3)},
        ).get_json()
        assert (
            client.post(
                "/recovery-codes/activate",
                headers=headers,
                json={"batch_id": replacement["batch_id"]},
            ).status_code
            == 200
        )
        with sqlite3.connect(db) as conn:
            assert conn.execute(
                "SELECT COUNT(*) FROM recovery_codes_v1 WHERE batch_id = ?",
                (batch["batch_id"],),
            ).fetchone() == (0,)
            assert conn.execute(
                "SELECT state FROM recovery_batches_v1 WHERE batch_id = ?",
                (replacement["batch_id"],),
            ).fetchone() == ("active",)
