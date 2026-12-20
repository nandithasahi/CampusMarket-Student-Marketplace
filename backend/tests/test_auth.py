from datetime import datetime, timedelta, timezone
import re

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.user import User
from app.services.email import InMemoryEmailProvider


def _extract_token(body: str) -> str:
    match = re.search(r"token=([A-Za-z0-9_\-]+)", body)
    assert match is not None, f"Verification token not found in email body: {body}"
    return match.group(1)


def _register_and_verify(
    client: TestClient,
    email_outbox: InMemoryEmailProvider,
    email: str = "alice@stanford.edu",
    password: str = "StrongPass123!",
) -> None:
    res = client.post(
        "/api/v1/auth/register",
        json={"email": email, "full_name": "Alice Student", "password": password},
    )
    assert res.status_code == 201
    assert len(email_outbox.outbox) == 1
    token = _extract_token(email_outbox.outbox[0].body)
    verify_res = client.post("/api/v1/auth/verify-email", json={"token": token})
    assert verify_res.status_code == 200


def test_register_rejects_non_college_email(
    client: TestClient, email_outbox: InMemoryEmailProvider
) -> None:
    res = client.post(
        "/api/v1/auth/register",
        json={
            "email": "alice@gmail.com",
            "full_name": "Alice Student",
            "password": "StrongPass123!",
        },
    )
    assert res.status_code == 422
    assert len(email_outbox.outbox) == 0


def test_register_rejects_duplicate_email(
    client: TestClient, email_outbox: InMemoryEmailProvider
) -> None:
    payload = {
        "email": "bob@iitb.ac.in",
        "full_name": "Bob Student",
        "password": "StrongPass123!",
    }
    assert client.post("/api/v1/auth/register", json=payload).status_code == 201
    dup = client.post("/api/v1/auth/register", json=payload)
    assert dup.status_code == 409


def test_login_blocked_until_email_verified(
    client: TestClient, email_outbox: InMemoryEmailProvider
) -> None:
    client.post(
        "/api/v1/auth/register",
        json={
            "email": "unverified@mit.edu",
            "full_name": "Unverified User",
            "password": "StrongPass123!",
        },
    )
    login_res = client.post(
        "/api/v1/auth/login",
        json={"email": "unverified@mit.edu", "password": "StrongPass123!"},
    )
    assert login_res.status_code == 403
    assert "verify" in login_res.json()["detail"].lower()


def test_verify_email_rejects_invalid_and_expired_tokens(
    client: TestClient,
    db_session: Session,
    email_outbox: InMemoryEmailProvider,
) -> None:
    bad = client.post("/api/v1/auth/verify-email", json={"token": "invalid-token-12345"})
    assert bad.status_code == 400

    client.post(
        "/api/v1/auth/register",
        json={
            "email": "expired@mit.edu",
            "full_name": "Expired User",
            "password": "StrongPass123!",
        },
    )
    token = _extract_token(email_outbox.outbox[0].body)
    user = db_session.scalar(select(User).where(User.email == "expired@mit.edu"))
    assert user is not None
    user.verification_token_expires_at = datetime.now(timezone.utc) - timedelta(hours=1)
    db_session.commit()

    expired_res = client.post("/api/v1/auth/verify-email", json={"token": token})
    assert expired_res.status_code == 400


def test_login_wrong_password_and_rate_limiting(
    client: TestClient, email_outbox: InMemoryEmailProvider
) -> None:
    _register_and_verify(client, email_outbox, email="rate@stanford.edu")

    for _ in range(5):
        res = client.post(
            "/api/v1/auth/login",
            json={"email": "rate@stanford.edu", "password": "WrongPassword!"},
        )
        assert res.status_code == 401

    limited = client.post(
        "/api/v1/auth/login",
        json={"email": "rate@stanford.edu", "password": "StrongPass123!"},
    )
    assert limited.status_code == 429


def test_me_requires_valid_bearer_token(
    client: TestClient, email_outbox: InMemoryEmailProvider
) -> None:
    assert client.get("/api/v1/auth/me").status_code == 401
    assert (
        client.get(
            "/api/v1/auth/me", headers={"Authorization": "Bearer invalid.jwt.token"}
        ).status_code
        == 401
    )

    _register_and_verify(client, email_outbox, email="me@stanford.edu")
    login_res = client.post(
        "/api/v1/auth/login",
        json={"email": "me@stanford.edu", "password": "StrongPass123!"},
    )
    assert login_res.status_code == 200
    access_token = login_res.json()["access_token"]

    me_res = client.get(
        "/api/v1/auth/me", headers={"Authorization": f"Bearer {access_token}"}
    )
    assert me_res.status_code == 200
    data = me_res.json()
    assert data["email"] == "me@stanford.edu"
    assert data["is_verified"] is True
    assert data["role"] == "student"


def test_refresh_token_rotation_and_reuse_detection(
    client: TestClient, email_outbox: InMemoryEmailProvider
) -> None:
    _register_and_verify(client, email_outbox, email="rotate@stanford.edu")
    login_res = client.post(
        "/api/v1/auth/login",
        json={"email": "rotate@stanford.edu", "password": "StrongPass123!"},
    )
    first_refresh = login_res.json()["refresh_token"]

    # First rotation succeeds and returns a new refresh token
    rot_res = client.post("/api/v1/auth/refresh", json={"refresh_token": first_refresh})
    assert rot_res.status_code == 200
    second_refresh = rot_res.json()["refresh_token"]
    assert second_refresh != first_refresh

    # Reusing the old refresh token fails AND revokes the entire token family
    reuse_res = client.post("/api/v1/auth/refresh", json={"refresh_token": first_refresh})
    assert reuse_res.status_code == 401
    assert "reuse" in reuse_res.json()["detail"].lower()

    # The stolen/sibling second_refresh is now revoked too
    blocked_res = client.post("/api/v1/auth/refresh", json={"refresh_token": second_refresh})
    assert blocked_res.status_code == 401


def test_logout_revokes_refresh_token(
    client: TestClient, email_outbox: InMemoryEmailProvider
) -> None:
    _register_and_verify(client, email_outbox, email="logout@stanford.edu")
    login_res = client.post(
        "/api/v1/auth/login",
        json={"email": "logout@stanford.edu", "password": "StrongPass123!"},
    )
    refresh_token = login_res.json()["refresh_token"]

    logout_res = client.post("/api/v1/auth/logout", json={"refresh_token": refresh_token})
    assert logout_res.status_code == 200

    reuse_res = client.post("/api/v1/auth/refresh", json={"refresh_token": refresh_token})
    assert reuse_res.status_code == 401
