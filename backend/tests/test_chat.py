import re

from fastapi.testclient import TestClient

from app.models.marketplace import Category
from app.services.email import InMemoryEmailProvider


def _auth_token(
    client: TestClient, email_outbox: InMemoryEmailProvider, email: str
) -> str:
    reg = client.post(
        "/api/v1/auth/register",
        json={"email": email, "full_name": "Chat User", "password": "StrongPass123!"},
    )
    assert reg.status_code == 201
    token = re.search(r"token=([A-Za-z0-9_\-]+)", email_outbox.outbox[-1].body).group(1)
    assert client.post("/api/v1/auth/verify-email", json={"token": token}).status_code == 200
    login = client.post(
        "/api/v1/auth/login", json={"email": email, "password": "StrongPass123!"}
    )
    return login.json()["access_token"]


def test_conversation_uniqueness_and_participant_authorization(
    client: TestClient,
    email_outbox: InMemoryEmailProvider,
    sample_category: Category,
) -> None:
    seller_tok = _auth_token(client, email_outbox, "cseller@stanford.edu")
    buyer_tok = _auth_token(client, email_outbox, "cbuyer@stanford.edu")
    outsider_tok = _auth_token(client, email_outbox, "coutsider@stanford.edu")

    listing_id = client.post(
        "/api/v1/listings",
        headers={"Authorization": f"Bearer {seller_tok}"},
        json={
            "category_id": str(sample_category.id),
            "title": "Physics Textbook",
            "description": "University Physics 15th ed.",
            "price_cents": 3000,
        },
    ).json()["id"]

    # Seller cannot start a buyer chat on own listing
    assert (
        client.post(
            "/api/v1/conversations",
            headers={"Authorization": f"Bearer {seller_tok}"},
            json={"listing_id": listing_id},
        ).status_code
        == 400
    )

    # Buyer starts conversation (idempotent on repeat)
    c1 = client.post(
        "/api/v1/conversations",
        headers={"Authorization": f"Bearer {buyer_tok}"},
        json={"listing_id": listing_id},
    )
    assert c1.status_code == 201
    c2 = client.post(
        "/api/v1/conversations",
        headers={"Authorization": f"Bearer {buyer_tok}"},
        json={"listing_id": listing_id},
    )
    assert c2.json()["id"] == c1.json()["id"]
    convo_id = c1.json()["id"]

    # Outsider cannot read or send messages
    assert (
        client.get(
            f"/api/v1/conversations/{convo_id}/messages",
            headers={"Authorization": f"Bearer {outsider_tok}"},
        ).status_code
        == 403
    )
    assert (
        client.post(
            f"/api/v1/conversations/{convo_id}/messages",
            headers={"Authorization": f"Bearer {outsider_tok}"},
            json={"body": "Sneaking in"},
        ).status_code
        == 403
    )


def test_websocket_realtime_chat_and_rate_limit(
    client: TestClient,
    email_outbox: InMemoryEmailProvider,
    sample_category: Category,
) -> None:
    seller_tok = _auth_token(client, email_outbox, "wsseller@stanford.edu")
    buyer_tok = _auth_token(client, email_outbox, "wsbuyer@stanford.edu")

    listing_id = client.post(
        "/api/v1/listings",
        headers={"Authorization": f"Bearer {seller_tok}"},
        json={
            "category_id": str(sample_category.id),
            "title": "Desk Chair",
            "description": "Ergonomic mesh chair.",
            "price_cents": 4500,
        },
    ).json()["id"]

    convo_id = client.post(
        "/api/v1/conversations",
        headers={"Authorization": f"Bearer {buyer_tok}"},
        json={"listing_id": listing_id},
    ).json()["id"]

    # WebSocket real-time send + receive between buyer and seller
    with client.websocket_connect(
        f"/api/v1/ws/conversations/{convo_id}?token={buyer_tok}"
    ) as ws_buyer:
        with client.websocket_connect(
            f"/api/v1/ws/conversations/{convo_id}?token={seller_tok}"
        ) as ws_seller:
            ws_buyer.send_json({"body": "Is this still available?"})
            msg_for_buyer = ws_buyer.receive_json()
            msg_for_seller = ws_seller.receive_json()
            assert msg_for_buyer["body"] == "Is this still available?"
            assert msg_for_seller["body"] == "Is this still available?"

    # REST history confirms message persisted
    history = client.get(
        f"/api/v1/conversations/{convo_id}/messages",
        headers={"Authorization": f"Bearer {seller_tok}"},
    )
    assert history.status_code == 200
    assert len(history.json()["items"]) == 1

    # Rate limiting: 29 more messages succeed, 31st hits 429
    for i in range(29):
        res = client.post(
            f"/api/v1/conversations/{convo_id}/messages",
            headers={"Authorization": f"Bearer {buyer_tok}"},
            json={"body": f"msg {i}"},
        )
        assert res.status_code == 201

    limited = client.post(
        f"/api/v1/conversations/{convo_id}/messages",
        headers={"Authorization": f"Bearer {buyer_tok}"},
        json={"body": "over limit"},
    )
    assert limited.status_code == 429
