from abc import ABC, abstractmethod
import base64
import json
import logging
import re
import statistics

import httpx
from pydantic import BaseModel, Field

from app.core.config import get_settings

logger = logging.getLogger(__name__)

# Simple rule-based keywords for deterministic moderation fallback
PROHIBITED_KEYWORDS = (
    "stolen",
    "counterfeit",
    "fake id",
    "prescription drugs",
    "weed",
    "weapon",
    "firearm",
    "exam answers",
    "leaked exam",
    "crypto scam",
)


class ListingDraftResult(BaseModel):
    title: str
    description: str
    category_slug: str = "other"
    suggested_price_cents: int = Field(ge=0)
    used_fallback: bool = False
    provider: str = "fallback"


class PriceSuggestionResult(BaseModel):
    min_cents: int = Field(ge=0)
    suggested_cents: int = Field(ge=0)
    max_cents: int = Field(ge=0)
    rationale: str
    used_fallback: bool = False
    provider: str = "fallback"


class ModerationCheckResult(BaseModel):
    flagged: bool
    reason: str
    confidence: float = Field(ge=0.0, le=1.0)
    used_fallback: bool = False
    provider: str = "fallback"


def fallback_draft_listing(hint: str = "", category_slug: str = "other") -> ListingDraftResult:
    """Deterministic non-AI listing draft used when LLM is disabled or times out."""
    clean_hint = hint.strip()
    title = clean_hint[:80].title() if clean_hint else "Campus Item for Sale"
    description = (
        f"{clean_hint}. Good condition. Available for campus pickup."
        if clean_hint
        else "Gently used item in good condition. Message for details and campus pickup."
    )
    return ListingDraftResult(
        title=title,
        description=description,
        category_slug=category_slug or "other",
        suggested_price_cents=1500,
        used_fallback=True,
        provider="fallback",
    )


def fallback_suggest_price(
    comparable_prices: list[int],
    category_slug: str = "other",
) -> PriceSuggestionResult:
    """Deterministic price suggestion using median/quartiles of comparable listings."""
    if not comparable_prices:
        return PriceSuggestionResult(
            min_cents=1000,
            suggested_cents=2000,
            max_cents=3500,
            rationale=f"No comparable listings found in '{category_slug}'; showing default campus range.",
            used_fallback=True,
            provider="fallback",
        )
    ordered = sorted(p for p in comparable_prices if p >= 0)
    median_val = int(statistics.median(ordered))
    low = ordered[max(0, len(ordered) // 4)]
    high = ordered[min(len(ordered) - 1, (len(ordered) * 3) // 4)]
    return PriceSuggestionResult(
        min_cents=low,
        suggested_cents=median_val,
        max_cents=max(high, median_val),
        rationale=f"Based on {len(ordered)} comparable listing(s) in '{category_slug}'.",
        used_fallback=True,
        provider="fallback",
    )


def fallback_moderation_check(title: str, description: str) -> ModerationCheckResult:
    """Deterministic keyword-based moderation fallback."""
    text = f"{title} {description}".lower()
    for term in PROHIBITED_KEYWORDS:
        if re.search(rf"\b{re.escape(term)}\b", text):
            return ModerationCheckResult(
                flagged=True,
                reason=f"Matched prohibited keyword rule: '{term}'.",
                confidence=0.75,
                used_fallback=True,
                provider="fallback",
            )
    return ModerationCheckResult(
        flagged=False,
        reason="No prohibited terms detected by rule-based check.",
        confidence=0.6,
        used_fallback=True,
        provider="fallback",
    )


def _extract_json_object(raw_text: str) -> dict[str, object]:
    """Extract the first JSON object from an LLM text response."""
    cleaned = raw_text.strip()
    if cleaned.startswith("```"):
        cleaned = re.sub(r"^```(?:json)?\s*|\s*```$", "", cleaned, flags=re.IGNORECASE).strip()
    start = cleaned.find("{")
    end = cleaned.rfind("}")
    if start == -1 or end == -1 or end < start:
        raise ValueError("No JSON object found in LLM response")
    return json.loads(cleaned[start : end + 1])


class LLMProvider(ABC):
    """
    Interface for LLM providers (Gemini, local Ollama, or disabled).

    PRIVACY RULE: Never pass private chat messages to any external LLMProvider.
    Only public listing photos, titles, descriptions, and categories are allowed.
    """

    name: str = "base"

    @abstractmethod
    def draft_listing(
        self,
        image_bytes: bytes | None,
        content_type: str | None,
        hint: str = "",
        category_slug: str = "other",
    ) -> ListingDraftResult:
        """Generate a listing draft from an optional photo and text hint."""

    @abstractmethod
    def suggest_price(
        self,
        title: str,
        description: str,
        category_slug: str,
        comparable_prices: list[int],
    ) -> PriceSuggestionResult:
        """Suggest a price range in cents for a listing."""

    @abstractmethod
    def check_moderation(self, title: str, description: str) -> ModerationCheckResult:
        """Check listing text for prohibited/spam content."""


class DisabledLLMProvider(LLMProvider):
    """No-op provider used when LLM_PROVIDER=none. Always returns deterministic fallbacks."""

    name = "none"

    def draft_listing(
        self,
        image_bytes: bytes | None,
        content_type: str | None,
        hint: str = "",
        category_slug: str = "other",
    ) -> ListingDraftResult:
        return fallback_draft_listing(hint=hint, category_slug=category_slug)

    def suggest_price(
        self,
        title: str,
        description: str,
        category_slug: str,
        comparable_prices: list[int],
    ) -> PriceSuggestionResult:
        return fallback_suggest_price(comparable_prices, category_slug=category_slug)

    def check_moderation(self, title: str, description: str) -> ModerationCheckResult:
        return fallback_moderation_check(title, description)


class GeminiLLMProvider(LLMProvider):
    """Gemini REST implementation with strict timeouts and deterministic fallbacks."""

    name = "gemini"

    def __init__(self, api_key: str, model: str, timeout_seconds: float) -> None:
        self.api_key = api_key
        self.model = model
        self.timeout_seconds = timeout_seconds

    def _generate_text(
        self,
        prompt: str,
        image_bytes: bytes | None = None,
        content_type: str | None = None,
    ) -> str:
        url = (
            f"https://generativelanguage.googleapis.com/v1beta/models/"
            f"{self.model}:generateContent?key={self.api_key}"
        )
        parts: list[dict[str, object]] = [{"text": prompt}]
        if image_bytes and content_type:
            parts.append(
                {
                    "inline_data": {
                        "mime_type": content_type,
                        "data": base64.b64encode(image_bytes).decode("ascii"),
                    }
                }
            )
        payload = {"contents": [{"parts": parts}]}
        with httpx.Client(timeout=self.timeout_seconds) as client:
            resp = client.post(url, json=payload)
            resp.raise_for_status()
            data = resp.json()
        return data["candidates"][0]["content"]["parts"][0]["text"]

    def draft_listing(
        self,
        image_bytes: bytes | None,
        content_type: str | None,
        hint: str = "",
        category_slug: str = "other",
    ) -> ListingDraftResult:
        try:
            prompt = (
                "Return ONLY JSON with keys: title, description, category_slug, "
                "suggested_price_cents (integer >= 0). "
                f"Create a concise student marketplace listing. Hint: {hint or 'none'}."
            )
            raw = self._generate_text(prompt, image_bytes=image_bytes, content_type=content_type)
            parsed = _extract_json_object(raw)
            return ListingDraftResult(
                title=str(parsed.get("title", "Campus Item"))[:160],
                description=str(parsed.get("description", "Good condition."))[:2000],
                category_slug=str(parsed.get("category_slug", category_slug)),
                suggested_price_cents=max(0, int(parsed.get("suggested_price_cents", 1500))),
                used_fallback=False,
                provider=self.name,
            )
        except Exception as exc:
            logger.warning("Gemini draft_listing failed, using fallback: %s", exc)
            return fallback_draft_listing(hint=hint, category_slug=category_slug)

    def suggest_price(
        self,
        title: str,
        description: str,
        category_slug: str,
        comparable_prices: list[int],
    ) -> PriceSuggestionResult:
        try:
            prompt = (
                "Return ONLY JSON with keys: min_cents, suggested_cents, max_cents, rationale. "
                f"Item: {title}. Description: {description}. Category: {category_slug}. "
                f"Comparable prices in cents: {comparable_prices[:20]}."
            )
            raw = self._generate_text(prompt)
            parsed = _extract_json_object(raw)
            return PriceSuggestionResult(
                min_cents=max(0, int(parsed["min_cents"])),
                suggested_cents=max(0, int(parsed["suggested_cents"])),
                max_cents=max(0, int(parsed["max_cents"])),
                rationale=str(parsed.get("rationale", "Estimated by Gemini.")),
                used_fallback=False,
                provider=self.name,
            )
        except Exception as exc:
            logger.warning("Gemini suggest_price failed, using fallback: %s", exc)
            return fallback_suggest_price(comparable_prices, category_slug=category_slug)

    def check_moderation(self, title: str, description: str) -> ModerationCheckResult:
        try:
            prompt = (
                "Return ONLY JSON with keys: flagged (bool), reason (str), confidence (0..1). "
                "Flag stolen goods, weapons, drugs, fake IDs, leaked exam answers, or scams. "
                f"Title: {title}\nDescription: {description}"
            )
            raw = self._generate_text(prompt)
            parsed = _extract_json_object(raw)
            return ModerationCheckResult(
                flagged=bool(parsed.get("flagged", False)),
                reason=str(parsed.get("reason", "Checked by Gemini.")),
                confidence=min(1.0, max(0.0, float(parsed.get("confidence", 0.5)))),
                used_fallback=False,
                provider=self.name,
            )
        except Exception as exc:
            logger.warning("Gemini check_moderation failed, using fallback: %s", exc)
            return fallback_moderation_check(title, description)


class OllamaLLMProvider(LLMProvider):
    """Local Ollama HTTP implementation with strict timeouts and fallbacks."""

    name = "ollama"

    def __init__(self, base_url: str, model: str, timeout_seconds: float) -> None:
        self.base_url = base_url.rstrip("/")
        self.model = model
        self.timeout_seconds = timeout_seconds

    def _generate_text(self, prompt: str) -> str:
        with httpx.Client(timeout=self.timeout_seconds) as client:
            resp = client.post(
                f"{self.base_url}/api/generate",
                json={"model": self.model, "prompt": prompt, "stream": False},
            )
            resp.raise_for_status()
            return str(resp.json()["response"])

    def draft_listing(
        self,
        image_bytes: bytes | None,
        content_type: str | None,
        hint: str = "",
        category_slug: str = "other",
    ) -> ListingDraftResult:
        try:
            prompt = (
                "Return ONLY JSON with keys: title, description, category_slug, "
                f"suggested_price_cents. Hint: {hint or 'campus item'}."
            )
            parsed = _extract_json_object(self._generate_text(prompt))
            return ListingDraftResult(
                title=str(parsed.get("title", "Campus Item"))[:160],
                description=str(parsed.get("description", "Good condition."))[:2000],
                category_slug=str(parsed.get("category_slug", category_slug)),
                suggested_price_cents=max(0, int(parsed.get("suggested_price_cents", 1500))),
                used_fallback=False,
                provider=self.name,
            )
        except Exception as exc:
            logger.warning("Ollama draft_listing failed, using fallback: %s", exc)
            return fallback_draft_listing(hint=hint, category_slug=category_slug)

    def suggest_price(
        self,
        title: str,
        description: str,
        category_slug: str,
        comparable_prices: list[int],
    ) -> PriceSuggestionResult:
        try:
            prompt = (
                "Return ONLY JSON with keys: min_cents, suggested_cents, max_cents, rationale. "
                f"Item: {title}. Category: {category_slug}. Comparables: {comparable_prices[:20]}."
            )
            parsed = _extract_json_object(self._generate_text(prompt))
            return PriceSuggestionResult(
                min_cents=max(0, int(parsed["min_cents"])),
                suggested_cents=max(0, int(parsed["suggested_cents"])),
                max_cents=max(0, int(parsed["max_cents"])),
                rationale=str(parsed.get("rationale", "Estimated by Ollama.")),
                used_fallback=False,
                provider=self.name,
            )
        except Exception as exc:
            logger.warning("Ollama suggest_price failed, using fallback: %s", exc)
            return fallback_suggest_price(comparable_prices, category_slug=category_slug)

    def check_moderation(self, title: str, description: str) -> ModerationCheckResult:
        try:
            prompt = (
                "Return ONLY JSON with keys: flagged (bool), reason (str), confidence (0..1). "
                f"Title: {title}\nDescription: {description}"
            )
            parsed = _extract_json_object(self._generate_text(prompt))
            return ModerationCheckResult(
                flagged=bool(parsed.get("flagged", False)),
                reason=str(parsed.get("reason", "Checked by Ollama.")),
                confidence=min(1.0, max(0.0, float(parsed.get("confidence", 0.5)))),
                used_fallback=False,
                provider=self.name,
            )
        except Exception as exc:
            logger.warning("Ollama check_moderation failed, using fallback: %s", exc)
            return fallback_moderation_check(title, description)


def get_llm_provider() -> LLMProvider:
    """Factory returning the configured LLMProvider (defaults to DisabledLLMProvider)."""
    settings = get_settings()
    provider = settings.llm_provider.strip().lower()
    if provider == "gemini" and settings.gemini_api_key:
        return GeminiLLMProvider(
            api_key=settings.gemini_api_key,
            model=settings.gemini_model,
            timeout_seconds=settings.llm_timeout_seconds,
        )
    if provider == "ollama":
        return OllamaLLMProvider(
            base_url=settings.ollama_base_url,
            model=settings.ollama_model,
            timeout_seconds=settings.llm_timeout_seconds,
        )
    return DisabledLLMProvider()
