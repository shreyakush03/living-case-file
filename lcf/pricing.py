"""What a run would cost at the provider's paid list price. Our runs used free tiers.

USD per million tokens (input, output), checked 24 December 2026:
https://aistudio.google.com/docs/pricing and https://console.groq.com/docs/model/openai/gpt-oss-120b
A model with no published price here has no estimate.
"""
from __future__ import annotations

PRICES = {
    "gemini-3.5-flash-lite": (0.30, 2.50),   # output includes thinking tokens
    "gemini-3.1-flash-lite": (0.25, 1.50),
    "openai/gpt-oss-120b": (0.33, 0.71),
}


def estimated_cost(model: str | None, input_tokens, output_tokens) -> float | None:
    """US dollars, or None when the price or the token counts are unknown."""
    if not model or input_tokens in (None, "") or output_tokens in (None, ""):
        return None
    # Folder names write "/" as "_".
    price = PRICES.get(model) or PRICES.get(model.replace("_", "/"))
    if price is None:
        return None
    return round((float(input_tokens) * price[0] + float(output_tokens) * price[1]) / 1e6, 6)
