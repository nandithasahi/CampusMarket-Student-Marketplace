import re

from fastapi.testclient import TestClient

from app.models.marketplace import Category
from app.services.email import InMemoryEmailProvider


def _auth_headers(
    client: TestClient, email_outbox: InMemoryEmailProvider, email: str
) -> dict[str, str]:
    reg = client.post(
        "/api/v1/auth/register",
        json={"email": email, "full_name": "Hardening User", "password": "StrongPass123!"},
    )
    assert reg.status_code == 201
    token = re.search(r"token=([A-Za-z0-9_\-]+)", email_outbox.outbox[-1].body).group(1)
    assert client.post("/api/v1/auth/verify-email", json={"token": token}).status_code == 200
    login = client.post(
        "/api/v1/auth/login", json={"email": email, "password": "StrongPass123!"}
    )
    return {"Authorization": f"Bearer {login.json()['access_token']}"}


def test_security_headers_and_metrics_endpoint(client: TestClient) -> None:
    res = client.get("/health")
    assert res.status_code == 200
    assert res.headers["X-Content-Type-Options"] == "nosniff"
    assert res.headers["X-Frame-Options"] == "DENY"
    assert res.headers["Referrer-Policy"] == "strict-origin-when-cross-origin"
    assert "Permissions-Policy" in res.headers
    assert "Content-Security-Policy" in res.headers

    m = client.get("/metrics")
    assert m.status_code == 200
    data = m.json()
    assert data["total_requests"] >= 1
    assert "avg_latency_ms" in data
    assert "p95_latency_ms" in data


def test_idempotency_key_prevents_duplicate_listing(
    client: TestClient,
    email_outbox: InMemoryEmailProvider,
    sample_category: Category,
) -> None:
    headers = _auth_headers(client, email_outbox, "idem@stanford.edu")
    headers_with_key = {**headers, "Idempotency-Key": "create-req-001"}
    payload = {
        "category_id": str(sample_category.id),
        "title": "Single Listing",
        "description": "Should only be created once on retry.",
        "price_cents": 2000,
    }

    r1 = client.post("/api/v1/listings", headers=headers_with_key, json=payload)
    r2 = client.post("/api/v1/listings", headers=headers_with_key, json=payload)
    assert r1.status_code == 201
    assert r2.status_code == 201
    assert r1.json()["id"] == r2.json()["id"]

    # Confirm only 1 row exists
    listing_page = client.get("/api/v1/listings").json()
    assert len(listing_page["items"]) == 1


def test_account_deletion_removes_user_and_revokes_token(
    client: TestClient,
    email_outbox: InMemoryEmailProvider,
) -> None:
    headers = _auth_headers(client, email_outbox, "delete_me@stanford.edu")
    assert client.get("/api/v1/auth/me", headers=headers).status_code == 200

    del_res = client.delete("/api/v1/auth/me", headers=headers)
    assert del_res.status_code == 200

    # Subsequent calls with the old JWT must fail
    assert client.get("/api/v1/auth/me", headers=headers).status_code == 401
