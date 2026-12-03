"""Theo dõi kết quả bằng dữ liệu THẬT.

Nguồn hợp lệ:
1. YouTube Data API: lượt xem/like của các Shorts đã đăng (tự động).
2. Báo cáo từ chương trình affiliate (Shopee/Lazada/AccessTrade...): người dùng tải CSV từ
   trang quản lý rồi nhập bằng `import-report`. Shopee/Lazada không có API công khai cho tài
   khoản cá nhân nên đây là cách hợp lệ. Không có dữ liệu thì để trống, không ước lượng.
"""

from __future__ import annotations

import csv
import unicodedata
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

from .config import (
    METRICS_HEADERS,
    METRICS_TAB,
    SCHEDULE_TAB,
    STATUS_PUBLISHED,
)
from .models import parse_money
from .publishers import Http, fetch_youtube_stats
from .sheets import SheetsLike

ALIASES = {
    "product_id": ["product_id", "sub_id", "subid", "utm_content", "ma san pham", "id san pham"],
    "date": ["date", "ngay", "ngay dat hang", "click date"],
    "clicks": ["clicks", "click", "luot click", "luot nhap", "so click"],
    "orders": ["orders", "order", "don hang", "so don", "so don hang"],
    "commission_vnd": ["commission_vnd", "commission", "hoa hong", "hoa hong du kien", "tong hoa hong"],
    "platform": ["platform", "nen tang", "san"],
}


def _fold(text: str) -> str:
    text = text.replace("đ", "d").replace("Đ", "D")
    text = unicodedata.normalize("NFD", text)
    return "".join(c for c in text if not unicodedata.combining(c)).strip().lower().replace("_", " ")


def map_columns(headers: list[str]) -> dict[str, str]:
    folded = {_fold(h): h for h in headers}
    mapping = {}
    for field_name, names in ALIASES.items():
        for name in names:
            if _fold(name) in folded:
                mapping[field_name] = folded[_fold(name)]
                break
    return mapping


@dataclass
class ImportResult:
    added: int = 0
    duplicates: int = 0
    errors: list[str] = field(default_factory=list)


def _int(value) -> int | str:
    number = parse_money(value)
    return int(number) if number is not None else ""


def import_report(sheets: SheetsLike, csv_path: str | Path, source: str, now: datetime) -> ImportResult:
    result = ImportResult()
    with open(csv_path, newline="", encoding="utf-8-sig") as handle:
        reader = csv.DictReader(handle)
        mapping = map_columns(reader.fieldnames or [])
        rows = list(reader)

    missing = [name for name in ("product_id", "date") if name not in mapping]
    if missing:
        result.errors.append(
            f"Thiếu cột bắt buộc {missing}. Cột tìm thấy: {reader.fieldnames}. "
            "Cần cột mã sản phẩm (product_id/sub_id) và ngày (date)."
        )
        return result
    if not any(k in mapping for k in ("clicks", "orders", "commission_vnd")):
        result.errors.append("Không có cột clicks/orders/commission nào để nhập.")
        return result

    sheets.ensure_tab(METRICS_TAB, METRICS_HEADERS)
    _, existing = sheets.get_records(METRICS_TAB)
    seen = {
        (str(r.get("date")), str(r.get("product_id")), str(r.get("source")), str(r.get("platform")))
        for r in existing
    }

    new_rows = []
    for index, row in enumerate(rows, start=2):
        get = lambda key: row.get(mapping[key], "") if key in mapping else ""  # noqa: E731
        product_id, date = str(get("product_id")).strip(), str(get("date")).strip()[:10]
        if not product_id or not date:
            result.errors.append(f"Dòng {index}: thiếu product_id hoặc ngày")
            continue
        platform = _fold(str(get("platform"))) or ""
        key = (date, product_id, source, platform)
        if key in seen:
            result.duplicates += 1
            continue
        seen.add(key)
        new_rows.append(
            [date, product_id, platform, "", "", _int(get("clicks")), _int(get("orders")),
             _int(get("commission_vnd")), source, now.isoformat()]
        )

    sheets.append_rows(METRICS_TAB, new_rows)
    result.added = len(new_rows)
    return result


def collect_youtube_metrics(sheets: SheetsLike, http: Http, now: datetime) -> int:
    """Ghi 1 dòng/video/ngày. Chạy lại trong ngày không tạo trùng."""
    if not sheets.tab_exists(SCHEDULE_TAB):
        return 0
    _, schedule = sheets.get_records(SCHEDULE_TAB)
    published = {
        str(r["post_id"]).strip(): str(r["product_id"]).strip()
        for r in schedule
        if str(r.get("platform", "")).lower() == "youtube"
        and str(r.get("status", "")).strip() == STATUS_PUBLISHED
        and str(r.get("post_id", "")).strip()
    }
    if not published:
        return 0

    stats = fetch_youtube_stats(http, list(published))
    sheets.ensure_tab(METRICS_TAB, METRICS_HEADERS)
    _, existing = sheets.get_records(METRICS_TAB)
    today = now.date().isoformat()
    done = {
        str(r.get("product_id"))
        for r in existing
        if str(r.get("date")) == today and str(r.get("source")) == "youtube_api"
    }

    rows = [
        [today, product_id, "youtube", stats[video_id]["views"], stats[video_id]["likes"],
         "", "", "", "youtube_api", now.isoformat()]
        for video_id, product_id in published.items()
        if video_id in stats and product_id not in done
    ]
    sheets.append_rows(METRICS_TAB, rows)
    return len(rows)
