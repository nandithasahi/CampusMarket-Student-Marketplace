# Stage 5: AI Features (Behind Interfaces + Fallbacks)

## 1. Goal

Stage 5 adds **four optional AI features** to CampusMarket while keeping the entire app 100% functional when AI is disabled (`LLM_PROVIDER=none`):
- A swappable **`LLMProvider` interface** (`DisabledLLMProvider`, `GeminiLLMProvider`, and `OllamaLLMProvider`) with strict HTTP timeouts (`llm_timeout_seconds=8.0`).
- A swappable **`EmbeddingProvider` interface** (`DisabledEmbeddingProvider`, `SentenceTransformerProvider` using `all-MiniLM-L6-v2` 384-d vectors) + Alembic migration `0004_listing_embeddings` adding `embedding vector(384)` and an **HNSW** cosine index on PostgreSQL.
- Endpoints for **photo-to-draft**, **price suggestion**, **moderation check**, and **semantic search**.
- Deterministic **non-AI fallbacks** for every single feature (`used_fallback: true`).
- A small repeatable **evaluation harness** (`backend/evals/run_eval.py` + `eval_dataset.json`).
- Frontend **"Auto-fill Draft"** and **"Suggest Price"** buttons in `ListingFormPage.tsx`.

**Why this matters:** In production, LLM APIs rate-limit, time out, or get turned off to save cost. Putting AI behind an interface with deterministic fallbacks guarantees your core marketplace never goes down—and keeping private chat messages away from free-tier LLMs respects student privacy.

---

## 2. Concepts Explained

### Provider Interface Pattern (Dependency Inversion)
- Route handlers depend on `LLMProvider` (an abstract base class), never on `Gemini` or `Ollama` directly.
- Switching from free-tier Gemini to local Ollama (or turning AI off completely) is a single environment variable: `LLM_PROVIDER=none|gemini|ollama`.

### Timeouts & Graceful Degradation
- Every external LLM call uses `httpx.Client(timeout=self.timeout_seconds)`.
- If Gemini/Ollama times out, returns invalid JSON, or rejects a key, the provider logs a warning and returns the deterministic fallback (`fallback_draft_listing`, `fallback_suggest_price`, `fallback_moderation_check`) instead of crashing with `500 Internal Server Error`.

### Vector Embeddings & HNSW Indexes (`pgvector`)
- `all-MiniLM-L6-v2` converts text into a 384-number vector capturing *meaning* (`"math graphing tool"` lands near `"TI-84 Calculator"` even with few shared words).
- **HNSW (Hierarchical Navigable Small World)** is an approximate nearest-neighbor graph index in `pgvector` that finds top-$K$ similar listings in milliseconds without scanning every row.

### AI Privacy Boundary (Free-Tier Constraint)
- Free-tier Gemini prompts may be used by Google to improve products.
- Therefore, our AI endpoints **only accept public listing photos, titles, descriptions, and categories**—never private chat `messages` or user emails/passwords.

### Evaluation Harness (Evals)
- Instead of "vibe-checking" prompts, `backend/evals/run_eval.py` scores any `LLMProvider` against a small golden dataset (`eval_dataset.json`) for moderation accuracy and price-suggestion bounds.

---

## 3. Step-by-Step Log

1. **Updated config & migration `0004`** (`app/core/config.py`, `app/models/marketplace.py`, `alembic/versions/0004_listing_embeddings.py`): Added LLM/embedding settings and `embedding vector(384)` + HNSW index (with `embedding_json` for SQLite tests).
2. **Implemented `LLMProvider` & `EmbeddingProvider`** (`app/services/ai/llm.py`, `embeddings.py`, `__init__.py`): Added Gemini, Ollama, Disabled, SentenceTransformer, and deterministic fallbacks.
3. **Built AI schemas & API routes** (`app/schemas/ai.py`, `app/api/v1/ai.py`, `app/api/deps.py`, `app/main.py`): `/draft`, `/price-suggestion`, `/moderation-check`, `/semantic-search`.
4. **Created eval harness & tests** (`backend/evals/eval_dataset.json`, `run_eval.py`, `backend/tests/test_ai.py`): 29 total backend tests passing (89% coverage).
5. **Updated Frontend** (`endpoints.ts`, `schema.d.ts`, `ListingFormPage.tsx`): Added optional **Auto-fill Draft** and **Suggest Price** buttons that clearly label fallback output.

---

## 4. Key Code Walkthrough

### A. `backend/app/services/ai/llm.py` (Timeout + Fallback)
```python
        except Exception as exc:
            logger.warning("Gemini suggest_price failed, using fallback: %s", exc)
            return fallback_suggest_price(comparable_prices, category_slug=category_slug)
```
- Notice the `used_fallback: bool` flag on every response model: the frontend and logs always know whether an answer came from an LLM or the deterministic baseline.

### B. `backend/app/api/v1/ai.py` (Semantic Search with Keyword Fallback)
```python
    query_vec = embeddings.embed(q)
    if query_vec is not None:
        # Rank active listings by cosine similarity...
        if scored:
            return SemanticSearchResponse(items=..., mode="semantic")
    # Otherwise fall back to ILIKE keyword search with mode="keyword_fallback"
```

---

## 5. Decisions and Trade-offs

1. **Optional `ai` Dependency Group (`pyproject.toml`)**
   - *Choice:* Keep `sentence-transformers` and `pgvector` in `[project.optional-dependencies] ai`.
   - *Why:* Avoids installing multi-GB PyTorch wheels just to run auth/marketplace CI tests on Render's free tier (512 MB RAM!).
2. **REST via `httpx` for Gemini & Ollama vs. Heavy Vendor SDKs**
   - *Choice:* Direct `httpx` calls with explicit timeouts.
   - *Why:* Zero extra SDK bloat, easy to mock in `pytest`, uniform timeout behavior across providers.

---

## 6. How to Run and Test It Yourself

1. **Run all 29 backend tests:**
   ```powershell
   Push-Location backend
   .\.venv\Scripts\pytest.exe
   Pop-Location
   ```
2. **Run the offline eval harness:**
   ```powershell
   Push-Location backend
   .\.venv\Scripts\python.exe evals\run_eval.py
   Pop-Location
   ```
   *(Expected: `moderation_accuracy: 1.0`, `price_in_bounds_rate: 1.0` with the fallback provider.)*
3. **Optional: enable Gemini or Ollama in `.env`:**
   ```env
   LLM_PROVIDER=gemini
   GEMINI_API_KEY=your_key_here
   ```
   or
   ```env
   LLM_PROVIDER=ollama
   OLLAMA_BASE_URL=http://localhost:11434
   ```

---

## 7. Common Mistakes and Debugging Tips

- **Mistake 1: Sending chat messages to an LLM endpoint.**
  - *Why:* Violates our free-tier privacy boundary. Keep AI endpoints scoped strictly to public listing fields.
- **Mistake 2: Loading `SentenceTransformer` at module import time.**
  - *Fix:* We lazy-load it inside `_load()` so FastAPI startup stays instant when `EMBEDDINGS_ENABLED=false`.

---

## 8. Check Your Understanding

1. Why do we return `used_fallback: true` instead of raising HTTP `500` when Gemini times out?
2. What privacy rule governs what data can be sent to `GeminiLLMProvider`?
3. Why are `sentence-transformers` and `pgvector` placed in an optional dependency group?
4. What does `fallback_suggest_price` use when there *are* comparable listings in Postgres?
5. How does `semantic_search` behave when `EMBEDDINGS_ENABLED=false`?

<details>
<summary>Answers</summary>

1. So the core listing creation/search workflow never breaks during an LLM outage or quota limit, while remaining transparent to users and observability logs.
2. Only public listing photos, titles, descriptions, and categories may be sent—never private chat messages.
3. To keep the base container/install fast and within free-tier RAM/disk limits when AI embeddings aren't enabled.
4. It computes the sorted median and interquartile range (25th–75th percentile) of comparable active/reserved/sold listings in that category.
5. `DisabledEmbeddingProvider.embed()` returns `None`, so the route falls back cleanly to keyword `ILIKE` search with `mode="keyword_fallback"`.

</details>

---

## 9. Resume / Interview Angle

> "I integrated optional AI features—photo-to-listing drafts, price suggestions, moderation checks, and semantic search—behind swappable `LLMProvider` (Gemini/Ollama) and `EmbeddingProvider` (`all-MiniLM-L6-v2` + `pgvector` HNSW) interfaces. Every AI call enforces strict timeouts and degrades gracefully to deterministic fallbacks (median comparable pricing, rule-based moderation, keyword search), backed by a repeatable evaluation harness and a strict privacy boundary excluding private chats from external APIs."
