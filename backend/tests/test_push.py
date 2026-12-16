from uuid import uuid4

import pytest
import requests

from app.main import create_app
from app.push import Sender
from app.sqlite_storage import SqliteStorage

DEVICE = f"/push/devices/{uuid4()}"
HEADERS = {"Authorization": "Bearer owner"}
OTHER = {"Authorization": "Bearer other"}
ENDPOINT = "https://web.push.apple.com/token"
SUBJECT = "mailto:owner@example.org"


def subscription(endpoint=ENDPOINT):
    return {
        "subscription": {
            "endpoint": endpoint,
            "keys": {"auth": "a" * 22, "p256dh": Sender("b" * 43, SUBJECT).public_key},
        }
    }


@pytest.fixture
def push(tmp_path, monkeypatch):
    monkeypatch.setenv("VAPID_PRIVATE_KEY", "a" * 43)
    monkeypatch.setenv("VAPID_SUBJECT", SUBJECT)
    path = tmp_path / "push.db"
    store = SqliteStorage(path)
    store.upsert_code({"code": "OWNER1", "created_at": "now"})
    for token in ("owner", "other"):
        store.add_hashed_token("OWNER1", token, "now")
    with create_app(path).test_client() as client:
        yield client, store
    store.close()


def test_push_device_lifecycle(push):
    client, store = push
    assert client.get("/push/config").status_code == 401
    assert client.post(DEVICE, json=subscription()).status_code == 401
    assert len(client.get("/push/config", headers=HEADERS).json["publicKey"]) == 87
    for endpoint in [ENDPOINT, "https://fcm.googleapis.com/fcm/send/abc:def"]:
        assert client.post(DEVICE, json=subscription(endpoint), headers=HEADERS).json[
            "enabled"
        ]
    assert client.get(DEVICE, headers=OTHER).json == {"enabled": False}
    assert client.post(DEVICE, json=subscription(), headers=OTHER).status_code == 409
    assert client.post(DEVICE + "/test", headers=OTHER).status_code == 404
    client.delete(DEVICE, headers=OTHER)
    assert client.get(DEVICE, headers=HEADERS).json == {"enabled": True}
    client.delete(DEVICE, headers=HEADERS)
    assert client.get(DEVICE, headers=HEADERS).json == {"enabled": False}

    client.post(DEVICE, json=subscription(), headers=HEADERS)
    session = next(s for s in store.list_sessions("OWNER1", "owner") if s["current"])
    store.record_recovery_verification("OWNER1", "proof")
    store.revoke_session("OWNER1", str(session["id"]), "proof")
    assert client.post(DEVICE + "/test", headers=HEADERS).status_code == 401
    assert client.post(DEVICE, json=subscription(), headers=OTHER).status_code == 200


def test_invalid_registration(push):
    client, _ = push
    for data in [
        subscription("https://example.org/foo"),
        subscription("http://web.push.apple.com/token"),
        {"subscription": {}},
    ]:
        assert client.post(DEVICE, json=data, headers=HEADERS).status_code == 400


@pytest.mark.parametrize(
    "status, expected", [(201, 200), (307, 502), (404, 410), (410, 410), (503, 502)]
)
def test_encrypted_test_delivery(push, monkeypatch, status, expected, caplog):
    client, _ = push
    client.post(DEVICE, json=subscription(), headers=HEADERS)

    def capture(self, url, **kwargs):
        assert url == ENDPOINT
        assert kwargs["allow_redirects"] is False
        assert b'"kind"' not in kwargs["data"]
        assert kwargs["headers"]["authorization"].startswith("vapid ")
        response = requests.Response()
        response.status_code = status
        response._content = b"private response"
        return response

    monkeypatch.setattr(requests.Session, "post", capture)
    assert client.post(DEVICE + "/test", headers=HEADERS).status_code == expected
    assert client.get(DEVICE, headers=HEADERS).json["enabled"] == (expected != 410)
    assert "private response" not in caplog.text
    assert ENDPOINT not in caplog.text


def test_disabled_without_credentials(tmp_path, monkeypatch):
    monkeypatch.setenv("VAPID_PRIVATE_KEY", "")
    path = tmp_path / "disabled.db"
    store = SqliteStorage(path)
    store.upsert_code({"code": "OWNER1", "created_at": "now"})
    store.add_hashed_token("OWNER1", "owner", "now")
    with create_app(path).test_client() as client:
        assert client.get("/push/config", headers=HEADERS).json == {"publicKey": None}
        assert (
            client.post(DEVICE, json=subscription(), headers=HEADERS).status_code == 503
        )
    store.close()
