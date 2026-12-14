"""Timing diagnostics and variant ambiguity analysis helpers for retrieval."""

from __future__ import annotations

import time
from collections import Counter
from collections.abc import Sequence

from app.retrieval.contracts import AmbiguitySummary
from app.schemas.api import ProductOut


class StageTimer:
    """High-resolution wall-clock stopwatch recording per-stage latencies in milliseconds."""

    def __init__(self) -> None:
        self._t0 = time.perf_counter()
        self._last = self._t0
        self.stages: dict[str, float] = {}

    def mark(self, stage_name: str) -> float:
        now = time.perf_counter()
        elapsed_ms = round((now - self._last) * 1000.0, 3)
        self.stages[stage_name] = self.stages.get(stage_name, 0.0) + elapsed_ms
        self._last = now
        return elapsed_ms

    def total_ms(self) -> float:
        return round((time.perf_counter() - self._t0) * 1000.0, 3)


def compute_ambiguity_summary(products: Sequence[ProductOut]) -> AmbiguitySummary:
    """Summarize price, stock, title, and attribute disagreement across matching variants."""
    n = len(products)
    if n == 0:
        return AmbiguitySummary()

    distinct_prices = sorted({p.price_inr for p in products})
    distinct_stocks = sorted({p.stock_status.value for p in products})
    title_counts = Counter(p.title for p in products)
    identical_collision = any(cnt > 1 for cnt in title_counts.values())

    all_keys = sorted({k for p in products for k in p.attributes})
    differing_keys: list[str] = []
    if n > 1:
        for k in all_keys:
            observed = {repr((k in p.attributes, p.attributes.get(k))) for p in products}
            if len(observed) > 1:
                differing_keys.append(k)

    return AmbiguitySummary(
        has_multiple_variants=(n > 1),
        variant_count=n,
        distinct_prices=distinct_prices,
        distinct_stock_statuses=distinct_stocks,
        differing_attribute_keys=differing_keys,
        identical_title_collision=identical_collision,
    )
