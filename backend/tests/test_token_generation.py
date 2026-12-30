"""
Tests for token generation endpoint (Phase 1.1).

The token generation flow:
1. User has a valid code
2. User exchanges code for a long-lived token
3. Token is stored and can be used for authentication
"""

import sqlite3
from pathlib import Path

import pytest

from app.main import create_app


@pytest.fixture()
def client(tmp_path: Path):
    """Create test client with temporary data file."""
    db_file = tmp_path / "data.db"
    app = create_app(db_file)
    app.config["TESTING"] = True
    with app.test_client() as client:
        yield client, db_file


def test_generate_token_requires_valid_code(client):
    """Token generation requires a valid code."""
    test_client, _data_file = client

    # Try to generate token without code
    response = test_client.post("/generate-token", json={})
    assert response.status_code == 400
    assert "error" in response.get_json()

    # Try with invalid code
    response = test_client.post("/generate-token", json={"code": "INVALID"})
    assert response.status_code == 400
    assert "error" in response.get_json()


def test_generate_token_with_valid_code(client):
    """Token is generated for a valid code."""
    test_client, _data_file = client

    # Generate a code first
    code_response = test_client.post("/generate-code")
    code = code_response.get_json()["code"]

    # Generate token with valid code
    token_response = test_client.post("/generate-token", json={"code": code})
    assert token_response.status_code == 200

    data = token_response.get_json()
    assert "token" in data
    token = data["token"]

    # Token should be a long string (32+ characters)
    assert len(token) >= 32
    assert isinstance(token, str)


def test_token_is_cryptographically_random(client):
    """Tokens should be cryptographically random (not predictable)."""
    test_client, _data_file = client

    # Generate two codes
    code1 = test_client.post("/generate-code").get_json()["code"]
    code2 = test_client.post("/generate-code").get_json()["code"]

    # Generate tokens for both
    token1 = test_client.post("/generate-token", json={"code": code1}).get_json()[
        "token"
    ]
    token2 = test_client.post("/generate-token", json={"code": code2}).get_json()[
        "token"
    ]

    # Tokens should be different
    assert token1 != token2

    # Tokens should be hex strings (using secrets.token_hex)
    assert all(c in "0123456789abcdef" for c in token1)
    assert all(c in "0123456789abcdef" for c in token2)


def test_token_authenticates_as_the_code_it_was_issued_for(client):
    """A generated token is accepted and resolves back to its code."""
    test_client, _data_file = client
    code = test_client.post("/generate-code").get_json()["code"]
    token = test_client.post("/generate-token", json={"code": code}).get_json()["token"]

    response = test_client.get("/code", headers={"Authorization": f"Bearer {token}"})

    assert response.get_json() == {"code": code}


def test_each_exchange_issues_a_distinct_valid_token(client):
    """Exchanging the same code twice issues independent tokens, and both work."""
    test_client, _data_file = client
    code = test_client.post("/generate-code").get_json()["code"]

    token1 = test_client.post("/generate-token", json={"code": code}).get_json()[
        "token"
    ]
    token2 = test_client.post("/generate-token", json={"code": code}).get_json()[
        "token"
    ]

    assert token1 != token2
    for token in (token1, token2):
        response = test_client.get(
            "/code", headers={"Authorization": f"Bearer {token}"}
        )
        assert response.status_code == 200


def test_token_issue_time_is_recorded_with_a_timezone(client):
    """Token issue time is stored as an ISO timestamp with a UTC offset."""
    test_client, db_file = client
    code = test_client.post("/generate-code").get_json()["code"]
    test_client.post("/generate-token", json={"code": code})

    with sqlite3.connect(db_file) as conn:
        (created_at,) = conn.execute(
            "SELECT created_at FROM auth_tokens WHERE code = ?", (code,)
        ).fetchone()

    assert created_at.endswith(("+00:00", "Z"))


def test_existing_endpoints_still_work(client):
    """Existing endpoints are not affected by token generation feature."""
    test_client, _data_file = client

    # Generate code (existing endpoint)
    code_response = test_client.post("/generate-code")
    assert code_response.status_code == 200
    code = code_response.get_json()["code"]

    # Login with code (existing endpoint)
    login_response = test_client.post("/login", json={"code": code})
    assert login_response.status_code == 200
