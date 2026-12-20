import re

from fastapi.testclient import TestClient

from app.models.marketplace import Category
from app.services.email import InMemoryEmailProvider
from app.services.storage import InMemoryStorageProvider


def _auth_headers(
    client: TestClient, email_outbox: InMemoryEmailProvider, email: str
) -> dict[str, str]:
    reg = client.post(
        "/api/v1/auth/register",
        json={"email": email, "full_name": "Campus User", "password": "StrongPass123!"},
    )
    assert reg.status_code == 201
    token = re.search(r"token=([A-Za-z0-9_\-]+)", email_outbox.outbox[-1].body).group(1)
    assert client.post("/api/v1/auth/verify-email", json={"token": token}).status_code == 200
    login = client.post(
        "/api/v1/auth/login", json={"email": email, "password": "StrongPass123!"}
    )
    assert login.status_code == 200
    return {"Authorization": f"Bearer {login.json()['access_token']}"}


def test_list_categories(client: TestClient, sample_category: Category) -> None:
    res = client.get("/api/v1/categories")
    assert res.status_code == 200
    data = res.json()
    assert len(data) == 1
    assert data[0]["slug"] == "textbooks"


def test_create_update_and_authorization_negative_cases(
    client: TestClient,
    email_outbox: InMemoryEmailProvider,
    sample_category: Category,
) -> None:
    seller_headers = _auth_headers(client, email_outbox, "seller@stanford.edu")
    other_headers = _auth_headers(client, email_outbox, "other@stanford.edu")

    create_res = client.post(
        "/api/v1/listings",
        headers=seller_headers,
        json={
            "category_id": str(sample_category.id),
            "title": "Linear Algebra Done Right",
            "description": "4th edition, clean pages, no highlights.",
            "price_cents": 2500,
            "listing_type": "sell",
            "publish": True,
        },
    )
    assert create_res.status_code == 201
    listing = create_res.json()
    listing_id = listing["id"]
    assert listing["status"] == "active"

    # Negative: User B cannot edit User A's listing
    forbidden_edit = client.patch(
        f"/api/v1/listings/{listing_id}",
        headers=other_headers,
        json={"price_cents": 100},
    )
    assert forbidden_edit.status_code == 403

    # Negative: User B cannot archive User A's listing
    forbidden_transition = client.post(
        f"/api/v1/listings/{listing_id}/transition",
        headers=other_headers,
        json={"target_status": "archived"},
    )
    assert forbidden_transition.status_code == 403

    # Owner edit succeeds
    ok_edit = client.patch(
        f"/api/v1/listings/{listing_id}",
        headers=seller_headers,
        json={"price_cents": 2000},
    )
    assert ok_edit.status_code == 200
    assert ok_edit.json()["price_cents"] == 2000


def test_cursor_pagination_and_search_filters(
    client: TestClient,
    email_outbox: InMemoryEmailProvider,
    sample_category: Category,
) -> None:
    seller_headers = _auth_headers(client, email_outbox, "paged@stanford.edu")

    for i in range(5):
        res = client.post(
            "/api/v1/listings",
            headers=seller_headers,
            json={
                "category_id": str(sample_category.id),
                "title": f"Calculus Textbook Vol {i}",
                "description": "Great condition textbook for math.",
                "price_cents": 1000 + i * 500,
                "listing_type": "sell" if i % 2 == 0 else "lend",
            },
        )
        assert res.status_code == 201

    # Page 1 (limit=2)
    p1 = client.get("/api/v1/listings?limit=2")
    assert p1.status_code == 200
    d1 = p1.json()
    assert len(d1["items"]) == 2
    assert d1["next_cursor"] is not None

    # Page 2 using cursor
    p2 = client.get(f"/api/v1/listings?limit=2&cursor={d1['next_cursor']}")
    assert p2.status_code == 200
    d2 = p2.json()
    assert len(d2["items"]) == 2
    ids_p1 = {x["id"] for x in d1["items"]}
    ids_p2 = {x["id"] for x in d2["items"]}
    assert ids_p1.isdisjoint(ids_p2)

    # Search + filter
    filtered = client.get("/api/v1/listings?q=Calculus&listing_type=lend&max_price=2000")
    assert filtered.status_code == 200
    assert len(filtered.json()["items"]) == 1

    # Invalid cursor rejected
    assert client.get("/api/v1/listings?cursor=not-a-valid-cursor").status_code == 400


def test_presigned_upload_validation_and_attachment(
    client: TestClient,
    email_outbox: InMemoryEmailProvider,
    storage_provider: InMemoryStorageProvider,
    sample_category: Category,
) -> None:
    seller_headers = _auth_headers(client, email_outbox, "img@stanford.edu")
    buyer_headers = _auth_headers(client, email_outbox, "imgbuyer@stanford.edu")

    listing_id = client.post(
        "/api/v1/listings",
        headers=seller_headers,
        json={
            "category_id": str(sample_category.id),
            "title": "Desk Lamp",
            "description": "LED desk lamp with dimmer.",
            "price_cents": 1500,
        },
    ).json()["id"]

    # Negative: non-owner cannot presign
    assert (
        client.post(
            f"/api/v1/listings/{listing_id}/images/presign",
            headers=buyer_headers,
            json={"content_type": "image/jpeg", "size_bytes": 1024},
        ).status_code
        == 403
    )

    # Negative: invalid MIME type
    assert (
        client.post(
            f"/api/v1/listings/{listing_id}/images/presign",
            headers=seller_headers,
            json={"content_type": "application/pdf", "size_bytes": 1024},
        ).status_code
        == 422
    )

    # Negative: file too large (> 5 MB)
    assert (
        client.post(
            f"/api/v1/listings/{listing_id}/images/presign",
            headers=seller_headers,
            json={"content_type": "image/png", "size_bytes": 10 * 1024 * 1024},
        ).status_code
        == 422
    )

    # Valid presign + attach
    presign = client.post(
        f"/api/v1/listings/{listing_id}/images/presign",
        headers=seller_headers,
        json={"content_type": "image/webp", "size_bytes": 2048},
    )
    assert presign.status_code == 200
    object_key = presign.json()["object_key"]
    assert presign.json()["expires_in"] == 600

    attach = client.post(
        f"/api/v1/listings/{listing_id}/images",
        headers=seller_headers,
        json={
            "object_key": object_key,
            "content_type": "image/webp",
            "size_bytes": 2048,
            "position": 0,
        },
    )
    assert attach.status_code == 201
    assert attach.json()["url"].startswith("https://storage.test/download/")


def test_favorites_add_and_remove(
    client: TestClient,
    email_outbox: InMemoryEmailProvider,
    sample_category: Category,
) -> None:
    seller_headers = _auth_headers(client, email_outbox, "favseller@stanford.edu")
    buyer_headers = _auth_headers(client, email_outbox, "favbuyer@stanford.edu")

    listing_id = client.post(
        "/api/v1/listings",
        headers=seller_headers,
        json={
            "category_id": str(sample_category.id),
            "title": "Mini Fridge",
            "description": "Works great for dorms.",
            "price_cents": 5000,
        },
    ).json()["id"]

    assert client.post(f"/api/v1/listings/{listing_id}/favorite", headers=buyer_headers).status_code == 200
    assert client.delete(f"/api/v1/listings/{listing_id}/favorite", headers=buyer_headers).status_code == 200
