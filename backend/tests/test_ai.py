import json
import re
from unittest.mock import patch

from fastapi.testclient import TestClient
import httpx
from sqlalchemy.orm import Session

from app.api.deps import get_embedding_service, get_llm_service
from app.main import app
from app.models.marketplace import Category, Listing
from app.services.ai import (
    DisabledEmbeddingProvider,
    DisabledLLMProvider,
    EmbeddingProvider,
    GeminiLLMProvider,
    OllamaLLMProvider,
    cosine_similarity,
    fallback_moderation_check,
    fallback_suggest_price,
)
from app.services.email import InMemoryEmailProvider
from evals.run_eval import run_eval


def _auth_headers(
    client: TestClient, email_outbox: InMemoryEmailProvider, email: str
) -> dict[str, str]:
    reg = client.post(
        "/api/v1/auth/register",
        json={"email": email, "full_name": "AI Tester", "password": "StrongPass123!"},
    )
    assert reg.status_code == 201
    token = re.search(r"token=([A-Za-z0-9_\-]+)", email_outbox.outbox[-1].body).group(1)
    assert client.post("/api/v1/auth/verify-email", json={"token": token}).status_code == 200
    login = client.post(
        "/api/v1/auth/login", json={"email": email, "password": "StrongPass123!"}
    )
    return {"Authorization": f"Bearer {login.json()['access_token']}"}


class _FakeEmbeddingProvider(EmbeddingProvider):
    enabled = True

    def embed(self, text: str) -> list[float] | None:
        t = text.lower()
        if "calc" in t or "math" in t or "graphing" in t:
            return [1.0, 0.0, 0.0]
        if "bike" in t or "scooter" in t or "cycle" in t:
            return [0.0, 1.0, 0.0]
        return [0.0, 0.0, 1.0]


def test_ai_endpoints_work_with_llm_disabled(
    client: TestClient,
    email_outbox: InMemoryEmailProvider,
    sample_category: Category,
) -> None:
    headers = _auth_headers(client, email_outbox, "ai_off@stanford.edu")
    app.dependency_overrides[get_llm_service] = lambda: DisabledLLMProvider()
    app.dependency_overrides[get_embedding_service] = lambda: DisabledEmbeddingProvider()

    # Seed a comparable listing
    client.post(
        "/api/v1/listings",
        headers=headers,
        json={
            "category_id": str(sample_category.id),
            "title": "TI-84 Graphing Calculator",
            "description": "Great for calculus exams.",
            "price_cents": 4000,
        },
    )

    draft = client.post(
        "/api/v1/ai/draft",
        headers=headers,
        json={"hint": "organic chemistry textbook", "category_slug": "textbooks"},
    )
    assert draft.status_code == 200
    assert draft.json()["used_fallback"] is True
    assert "Organic Chemistry" in draft.json()["title"]

    price = client.post(
        "/api/v1/ai/price-suggestion",
        headers=headers,
        json={"title": "TI-83 Calculator", "category_id": str(sample_category.id)},
    )
    assert price.status_code == 200
    assert price.json()["used_fallback"] is True
    assert price.json()["suggested_cents"] == 4000

    mod_ok = client.post(
        "/api/v1/ai/moderation-check",
        headers=headers,
        json={"title": "Desk Lamp", "description": "Clean LED lamp."},
    )
    assert mod_ok.status_code == 200
    assert mod_ok.json()["flagged"] is False

    mod_flag = client.post(
        "/api/v1/ai/moderation-check",
        headers=headers,
        json={"title": "Fake ID", "description": "Fast shipping."},
    )
    assert mod_flag.status_code == 200
    assert mod_flag.json()["flagged"] is True

    # Semantic search gracefully falls back to keyword search
    sem = client.get("/api/v1/ai/semantic-search?q=Calculator")
    assert sem.status_code == 200
    assert sem.json()["mode"] == "keyword_fallback"
    assert len(sem.json()["items"]) == 1


def test_semantic_search_ranks_by_cosine_similarity(
    client: TestClient,
    db_session: Session,
    email_outbox: InMemoryEmailProvider,
    sample_category: Category,
) -> None:
    headers = _auth_headers(client, email_outbox, "ai_sem@stanford.edu")
    fake_emb = _FakeEmbeddingProvider()
    app.dependency_overrides[get_embedding_service] = lambda: fake_emb

    c1 = client.post(
        "/api/v1/listings",
        headers=headers,
        json={
            "category_id": str(sample_category.id),
            "title": "Mountain Bicycle",
            "description": "21-speed commuter cycle.",
            "price_cents": 8000,
        },
    ).json()["id"]
    c2 = client.post(
        "/api/v1/listings",
        headers=headers,
        json={
            "category_id": str(sample_category.id),
            "title": "TI-84 Calculator",
            "description": "Graphing math tool.",
            "price_cents": 4500,
        },
    ).json()["id"]

    # Attach precomputed JSON embeddings
    bike = db_session.get(Listing, __import__("uuid").UUID(c1))
    calc = db_session.get(Listing, __import__("uuid").UUID(c2))
    assert bike is not None and calc is not None
    bike.embedding_json = json.dumps([0.0, 1.0, 0.0])
    calc.embedding_json = json.dumps([1.0, 0.0, 0.0])
    db_session.commit()

    res = client.get("/api/v1/ai/semantic-search?q=math+graphing")
    assert res.status_code == 200
    assert res.json()["mode"] == "semantic"
    assert res.json()["items"][0]["id"] == c2


def test_gemini_and_ollama_timeout_fallback() -> None:
    gemini = GeminiLLMProvider(api_key="fake-key", model="gemini-2.0-flash", timeout_seconds=0.1)
    with patch.object(
        gemini, "_generate_text", side_effect=httpx.TimeoutException("timed out")
    ):
        d = gemini.draft_listing(None, None, hint="desk fan")
        p = gemini.suggest_price("desk fan", "", "other", [1000, 2000])
        m = gemini.check_moderation("stolen laptop", "cheap")
        assert d.used_fallback is True
        assert p.used_fallback is True and p.suggested_cents == 1500
        assert m.used_fallback is True and m.flagged is True

    ollama = OllamaLLMProvider(base_url="http://localhost:11434", model="llama3.2", timeout_seconds=0.1)
    with patch.object(
        ollama, "_generate_text", side_effect=httpx.ConnectError("connection refused")
    ):
        assert ollama.draft_listing(None, None, hint="lamp").used_fallback is True
        assert ollama.suggest_price("lamp", "", "other", []).used_fallback is True
        assert ollama.check_moderation("ok item", "nice").flagged is False


def test_cosine_similarity_and_eval_harness() -> None:
    assert cosine_similarity([1.0, 0.0], [1.0, 0.0]) == 1.0
    assert cosine_similarity([1.0, 0.0], [0.0, 1.0]) == 0.0
    assert cosine_similarity([], [1.0]) == 0.0

    assert fallback_moderation_check("Desk", "Nice oak desk").flagged is False
    assert fallback_suggest_price([]).suggested_cents == 2000

    metrics = run_eval(DisabledLLMProvider())
    assert metrics["moderation_accuracy"] == 1.0
    assert metrics["price_in_bounds_rate"] == 1.0
