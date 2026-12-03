"""Giai đoạn 1: Products (đã duyệt) -> chấm điểm -> kịch bản/caption -> tab Scripts.

Chỉ GHI vào tab Scripts. Không sửa tab Products hay Posts.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone

from .config import (
    DEFAULT_DAILY_LIMIT,
    ELIGIBLE_PRODUCT_STATUSES,
    PRODUCTS_TAB,
    SCRIPTS_HEADERS,
    SCRIPTS_TAB,
    STATUS_NEEDS_REVIEW,
    STATUS_SCRIPT_DRAFT,
    VN_UTC_OFFSET_HOURS,
)
from .content import ContentPack, build_content
from .models import Product
from .scoring import ScoreResult, score_product
from .sheets import SheetsLike


@dataclass
class PlannedItem:
    product: Product
    score: ScoreResult
    content: ContentPack

    @property
    def status(self) -> str:
        has_risk = any(flag.startswith("RISKY_CLAIM") for flag in self.content.flags)
        return STATUS_NEEDS_REVIEW if has_risk else STATUS_SCRIPT_DRAFT


@dataclass
class RunSummary:
    dry_run: bool
    candidates: int = 0
    written: int = 0
    needs_review: int = 0
    skipped_not_ready: int = 0
    skipped_existing: int = 0
    invalid: list[tuple[str, list[str]]] = field(default_factory=list)
    items: list[PlannedItem] = field(default_factory=list)


def plan(
    records: list[dict],
    existing_ids: set[str],
    limit: int = DEFAULT_DAILY_LIMIT,
) -> tuple[list[PlannedItem], RunSummary]:
    summary = RunSummary(dry_run=True)
    candidates: list[PlannedItem] = []

    for record in records:
        status = str(record.get("status", "")).strip().upper()
        approved = str(record.get("approved", "")).strip().upper()
        if status not in ELIGIBLE_PRODUCT_STATUSES or approved != "YES":
            summary.skipped_not_ready += 1
            continue

        product = Product.from_record(record)
        label = product.product_id or f"dòng {product.row}"

        if not product.valid:
            summary.invalid.append((label, product.problems))
            continue
        if product.product_id in existing_ids:
            summary.skipped_existing += 1
            continue

        candidates.append(
            PlannedItem(product, score_product(product), build_content(product))
        )

    candidates.sort(key=lambda item: item.score.score, reverse=True)
    summary.candidates = len(candidates)
    return candidates[: max(0, limit)], summary


def to_row(item: PlannedItem, now: datetime) -> list:
    product, content = item.product, item.content
    return [
        product.product_id,
        product.name,
        product.affiliate_url,
        product.platform,
        item.score.score,
        content.hook,
        content.script_vi,
        json.dumps(
            [
                {"kind": s.kind, "text": s.text, "seconds": s.seconds}
                for s in content.scenes
            ],
            ensure_ascii=False,
        ),
        content.caption,
        " ".join(content.hashtags),
        content.cta,
        content.disclosure,
        content.est_seconds,
        "; ".join(content.flags),
        item.status,
        now.isoformat(),
    ]


def run_scripts(
    sheets: SheetsLike,
    limit: int = DEFAULT_DAILY_LIMIT,
    dry_run: bool = False,
    now: datetime | None = None,
) -> RunSummary:
    now = now or datetime.now(timezone(timedelta(hours=VN_UTC_OFFSET_HOURS)))

    _, records = sheets.get_records(PRODUCTS_TAB)

    existing_ids: set[str] = set()
    if sheets.tab_exists(SCRIPTS_TAB):
        # Kiểm tra schema trước khi đọc/ghi để không làm hỏng tab có sẵn.
        sheets.ensure_tab(SCRIPTS_TAB, SCRIPTS_HEADERS)
        _, scripts = sheets.get_records(SCRIPTS_TAB)
        existing_ids = {
            str(r.get("product_id", "")).strip()
            for r in scripts
            if str(r.get("product_id", "")).strip()
        }

    items, summary = plan(records, existing_ids, limit)
    summary.dry_run = dry_run
    summary.items = items
    summary.needs_review = sum(1 for i in items if i.status == STATUS_NEEDS_REVIEW)

    if dry_run or not items:
        return summary

    sheets.ensure_tab(SCRIPTS_TAB, SCRIPTS_HEADERS)
    sheets.append_rows(SCRIPTS_TAB, [to_row(item, now) for item in items])
    summary.written = len(items)
    return summary
