"""Small evaluation harness for CampusMarket AI features (moderation & price sanity)."""

import json
from pathlib import Path
import sys

# Allow running directly from backend/
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.services.ai import LLMProvider, get_llm_provider  # noqa: E402


def run_eval(provider: LLMProvider | None = None) -> dict[str, object]:
    llm = provider or get_llm_provider()
    dataset_path = Path(__file__).resolve().parent / "eval_dataset.json"
    data = json.loads(dataset_path.read_text(encoding="utf-8"))

    mod_correct = 0
    mod_total = len(data["moderation_cases"])
    for case in data["moderation_cases"]:
        res = llm.check_moderation(case["title"], case["description"])
        if res.flagged == case["expected_flagged"]:
            mod_correct += 1

    price_in_bounds = 0
    price_total = len(data["price_cases"])
    for case in data["price_cases"]:
        res = llm.suggest_price(
            title=case["title"],
            description="",
            category_slug=case["category_slug"],
            comparable_prices=case["comparable_prices"],
        )
        if (
            case["expected_min"] <= res.suggested_cents <= case["expected_max"]
            and res.min_cents <= res.suggested_cents <= res.max_cents
        ):
            price_in_bounds += 1

    return {
        "provider": llm.name,
        "moderation_accuracy": round(mod_correct / mod_total, 3) if mod_total else 0.0,
        "moderation_passed": mod_correct,
        "moderation_total": mod_total,
        "price_in_bounds_rate": round(price_in_bounds / price_total, 3) if price_total else 0.0,
        "price_passed": price_in_bounds,
        "price_total": price_total,
    }


if __name__ == "__main__":
    print(json.dumps(run_eval(), indent=2))
