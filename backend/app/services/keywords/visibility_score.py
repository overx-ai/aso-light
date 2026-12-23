from __future__ import annotations

import math
from collections.abc import Iterable

SEARCH_DEPTH = 200


def rank_weight(rank: int | None) -> float:
    """1 for the first place, falling on a log scale to 0 below the last place that is searched."""
    if rank is None:
        return 0.0
    return max(0.0, 1 - math.log(rank) / math.log(SEARCH_DEPTH + 1))


def visibility_score(terms: Iterable[tuple[int | None, int | None]]) -> int | None:
    """0-100 from (popularity, rank) pairs: the share of the searches that lead to the app's places.
    ``None`` when no term has a popularity."""
    weighted = [(popularity, rank) for popularity, rank in terms if popularity]
    if not weighted:
        return None
    total = sum(popularity for popularity, _ in weighted)
    return round(100 * sum(p * rank_weight(rank) for p, rank in weighted) / total)
