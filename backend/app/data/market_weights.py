"""How much a country counts in the average audit score.

Rough tiers by our own judgement: Apple publishes App Store billings per region only (2025: Greater
China 562, US 453, Europe 184, Japan 52 billion USD, most of it physical goods), not per country.
"""

from __future__ import annotations

DEFAULT_MARKET_WEIGHT = 1

MARKET_WEIGHTS: dict[str, int] = {
    "US": 10,
    "CN": 5, "JP": 5,
    "AU": 2, "CA": 2, "DE": 2, "FR": 2, "GB": 2, "KR": 2, "TW": 2,
}


def market_weight(country: str) -> int:
    return MARKET_WEIGHTS.get(country, DEFAULT_MARKET_WEIGHT)
