"""Chấm điểm sản phẩm từ dữ liệu THẬT trong Google Sheets.

Thiếu dữ liệu thì không đoán: thành phần đó bị bỏ qua và điểm xếp hạng bị
giảm nhẹ theo độ đầy đủ dữ liệu (completeness).
"""

from __future__ import annotations

import math
from dataclasses import dataclass

from .models import Product

WEIGHTS = {
    "commission": 40,
    "rating": 20,
    "sales": 20,
    "price": 10,
    "description": 10,
}


@dataclass
class ScoreResult:
    score: int
    completeness: float
    parts: dict


def _clamp(value: float) -> float:
    return max(0.0, min(1.0, value))


def _price_fit(price: float | None) -> float | None:
    """Vùng giá dễ chốt đơn qua video ngắn: 50k-500k VND."""
    if price is None or price <= 0:
        return None
    if 50_000 <= price <= 500_000:
        return 1.0
    if price < 50_000:
        return max(0.2, price / 50_000)
    if price <= 2_000_000:
        return 1.0 - 0.8 * (price - 500_000) / 1_500_000
    return 0.2


def score_product(product: Product) -> ScoreResult:
    parts: dict[str, float | None] = {
        "commission": (
            _clamp(product.commission_rate / 15.0)
            if product.commission_rate is not None
            else None
        ),
        "rating": (
            _clamp((product.rating - 3.5) / 1.5) if product.rating is not None else None
        ),
        "sales": (
            _clamp(math.log10(1 + product.sold_count) / 4.0)
            if product.sold_count is not None
            else None
        ),
        "price": _price_fit(product.price),
        "description": _clamp(len(product.description.split()) / 20.0),
    }

    available = {key: value for key, value in parts.items() if value is not None}
    available_weight = sum(WEIGHTS[key] for key in available)
    earned = sum(WEIGHTS[key] * value for key, value in available.items())

    normalized = earned / available_weight * 100 if available_weight else 0.0
    completeness = available_weight / sum(WEIGHTS.values())
    rank_value = normalized * (0.6 + 0.4 * completeness)

    return ScoreResult(
        score=int(round(rank_value)),
        completeness=round(completeness, 2),
        parts={key: (None if value is None else round(value, 2)) for key, value in parts.items()},
    )
