import re

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.marketplace import Category
from app.models.user import User
from app.services.email import InMemoryEmailProvider


def _auth_token(
    client: TestClient, email_outbox: InMemoryEmailProvider, email: str
) -> str:
    reg = client.post(
        "/api/v1/auth/register",
        json={"email": email, "full_name": "Test User", "password": "StrongPass123!"},
    )
    assert reg.status_code == 201
    token = re.search(r"token=([A-Za-z0-9_\-]+)", email_outbox.outbox[-1].body).group(1)
    assert client.post("/api/v1/auth/verify-email", json={"token": token}).status_code == 200
    login = client.post(
        "/api/v1/auth/login", json={"email": email, "password": "StrongPass123!"}
    )
    return login.json()["access_token"]


def test_reviews_require_sold_listing_and_prevent_duplicates(
    client: TestClient,
    email_outbox: InMemoryEmailProvider,
    sample_category: Category,
) -> None:
    seller_tok = _auth_token(client, email_outbox, "revseller@stanford.edu")
    buyer_tok = _auth_token(client, email_outbox, "revbuyer@stanford.edu")
    stranger_tok = _auth_token(client, email_outbox, "revstranger@stanford.edu")

    listing_id = client.post(
        "/api/v1/listings",
        headers={"Authorization": f"Bearer {seller_tok}"},
        json={
            "category_id": str(sample_category.id),
            "title": "Lab Coat",
            "description": "Size M, clean.",
            "price_cents": 1500,
        },
    ).json()["id"]

    # Cannot review an active listing
    assert (
        client.post(
            f"/api/v1/listings/{listing_id}/reviews",
            headers={"Authorization": f"Bearer {buyer_tok}"},
            json={"rating": 5, "comment": "Great"},
        ).status_code
        == 400
    )

    # Reserve and mark sold
    assert (
        client.post(
            f"/api/v1/listings/{listing_id}/reserve",
            headers={"Authorization": f"Bearer {buyer_tok}"},
        ).status_code
        == 200
    )
    assert (
        client.post(
            f"/api/v1/listings/{listing_id}/transition",
            headers={"Authorization": f"Bearer {seller_tok}"},
            json={"target_status": "sold"},
        ).status_code
        == 200
    )

    # Stranger cannot review
    assert (
        client.post(
            f"/api/v1/listings/{listing_id}/reviews",
            headers={"Authorization": f"Bearer {stranger_tok}"},
            json={"rating": 1, "comment": "Fake"},
        ).status_code
        == 403
    )

    # Buyer reviews seller once (succeeds), duplicate fails (409)
    rev = client.post(
        f"/api/v1/listings/{listing_id}/reviews",
        headers={"Authorization": f"Bearer {buyer_tok}"},
        json={"rating": 5, "comment": "Smooth handoff on campus!"},
    )
    assert rev.status_code == 201
    assert (
        client.post(
            f"/api/v1/listings/{listing_id}/reviews",
            headers={"Authorization": f"Bearer {buyer_tok}"},
            json={"rating": 4, "comment": "Second review"},
        ).status_code
        == 409
    )


def test_reports_admin_rbac_and_audit_log(
    client: TestClient,
    db_session: Session,
    email_outbox: InMemoryEmailProvider,
    sample_category: Category,
) -> None:
    seller_tok = _auth_token(client, email_outbox, "mod_seller@stanford.edu")
    reporter_tok = _auth_token(client, email_outbox, "mod_reporter@stanford.edu")
    admin_tok = _auth_token(client, email_outbox, "mod_admin@stanford.edu")

    # Promote admin_tok user in DB
    admin_user = db_session.scalar(select(User).where(User.email == "mod_admin@stanford.edu"))
    assert admin_user is not None
    admin_user.role = "admin"
    db_session.commit()

    listing_id = client.post(
        "/api/v1/listings",
        headers={"Authorization": f"Bearer {seller_tok}"},
        json={
            "category_id": str(sample_category.id),
            "title": "Suspicious Listing",
            "description": "Looks like spam.",
            "price_cents": 9999,
        },
    ).json()["id"]

    report_res = client.post(
        "/api/v1/reports",
        headers={"Authorization": f"Bearer {reporter_tok}"},
        json={
            "target_type": "listing",
            "target_id": listing_id,
            "reason": "Prohibited spam item",
        },
    )
    assert report_res.status_code == 201
    report_id = report_res.json()["id"]

    # Non-admin student blocked (403)
    assert (
        client.get(
            "/api/v1/admin/reports",
            headers={"Authorization": f"Bearer {reporter_tok}"},
        ).status_code
        == 403
    )

    # Admin lists and resolves report, archiving listing
    assert (
        client.get(
            "/api/v1/admin/reports",
            headers={"Authorization": f"Bearer {admin_tok}"},
        ).status_code
        == 200
    )
    resolve_res = client.post(
        f"/api/v1/admin/reports/{report_id}/resolve",
        headers={"Authorization": f"Bearer {admin_tok}"},
        json={
            "status": "resolved",
            "resolution_note": "Confirmed spam",
            "archive_listing": True,
        },
    )
    assert resolve_res.status_code == 200
    assert resolve_res.json()["status"] == "resolved"

    # Listing is now archived
    listing_after = client.get(f"/api/v1/listings/{listing_id}").json()
    assert listing_after["status"] == "archived"

    # Audit log recorded the action
    logs = client.get(
        "/api/v1/admin/audit-logs",
        headers={"Authorization": f"Bearer {admin_tok}"},
    ).json()
    assert len(logs) == 1
    assert "listing_archived" in logs[0]["action"]
