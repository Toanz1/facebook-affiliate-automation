"""Đăng các dòng Schedule đã đến giờ.

An toàn chống đăng trùng: đổi trạng thái sang PUBLISHING TRƯỚC khi gọi API. Nếu tiến trình
chết giữa chừng, dòng đó kẹt ở PUBLISHING để người dùng kiểm tra tay, không tự đăng lại.
"""

from __future__ import annotations

import shutil
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path

from .config import (
    MANUAL_DIR,
    MAX_PUBLISH_ATTEMPTS,
    OUTPUT_DIR,
    PRODUCTS_TAB,
    SCHEDULE_HEADERS,
    SCHEDULE_TAB,
    SCRIPTS_TAB,
    STATUS_FAILED,
    STATUS_MANUAL,
    STATUS_PLANNED,
    STATUS_PUBLISHED,
    STATUS_PUBLISHING,
    VN_UTC_OFFSET_HOURS,
)
from .content import short_name
from .sheets import SheetsLike
from .tts import TTS
from .videos import render_for_record

DUE_STATUSES = {STATUS_PLANNED, STATUS_FAILED}


@dataclass
class PublishSummary:
    published: int = 0
    manual: int = 0
    failed: list[tuple[str, str, str]] = field(default_factory=list)
    skipped_future: int = 0


def _set(sheets: SheetsLike, row: int, **values) -> None:
    for header, value in values.items():
        sheets.update_cell(SCHEDULE_TAB, row, header, value)


def write_manual_package(out_dir: Path, platform: str, product_id: str, video: Path, caption: str) -> Path:
    folder = Path(out_dir) / MANUAL_DIR / platform / product_id
    folder.mkdir(parents=True, exist_ok=True)
    shutil.copy2(video, folder / video.name)
    (folder / "caption.txt").write_text(caption, encoding="utf-8")
    return folder


def run_publish(
    sheets: SheetsLike,
    tts: TTS,
    publishers: dict,
    unavailable: dict[str, str] | None = None,
    out_dir: str | Path = OUTPUT_DIR,
    now: datetime | None = None,
    dry_run: bool = False,
) -> PublishSummary:
    now = now or datetime.now(timezone(timedelta(hours=VN_UTC_OFFSET_HOURS)))
    unavailable = unavailable or {}
    out_dir = Path(out_dir)
    summary = PublishSummary()

    if not sheets.tab_exists(SCHEDULE_TAB):
        return summary
    sheets.ensure_tab(SCHEDULE_TAB, SCHEDULE_HEADERS)
    _, schedule = sheets.get_records(SCHEDULE_TAB)
    _, scripts = sheets.get_records(SCRIPTS_TAB)
    _, products = sheets.get_records(PRODUCTS_TAB)
    script_by_id = {str(r.get("product_id", "")).strip(): r for r in scripts}
    product_by_id = {str(r.get("product_id", "")).strip(): r for r in products}

    for item in schedule:
        status = str(item.get("status", "")).strip()
        if status not in DUE_STATUSES:
            continue
        attempts = int(str(item.get("attempts") or 0) or 0)
        if status == STATUS_FAILED and attempts >= MAX_PUBLISH_ATTEMPTS:
            continue
        try:
            due = datetime.fromisoformat(str(item.get("scheduled_at", "")).strip())
        except ValueError:
            continue
        if due > now:
            summary.skipped_future += 1
            continue

        row = int(item["_row"])
        product_id = str(item.get("product_id", "")).strip()
        platform = str(item.get("platform", "")).strip().lower()
        script = script_by_id.get(product_id)
        if script is None:
            summary.failed.append((product_id, platform, "không thấy kịch bản trong tab Scripts"))
            continue
        if dry_run:
            continue

        _set(sheets, row, status=STATUS_PUBLISHING, attempts=attempts + 1, updated_at=now.isoformat())
        try:
            if not tts.is_real_voice:
                raise RuntimeError("Giọng đọc giả (silent), không đăng video không có tiếng")
            video_path = out_dir / f"{product_id}.mp4"
            if not video_path.exists():
                render_for_record(script, product_by_id.get(product_id, {}), tts, out_dir)

            caption = str(script.get("caption", ""))
            publisher = publishers.get(platform)
            if publisher is None:
                folder = write_manual_package(out_dir, platform, product_id, video_path, caption)
                reason = unavailable.get(platform, "chưa cấu hình nền tảng")
                _set(sheets, row, status=STATUS_MANUAL, error=f"{reason}; gói đăng tay: {folder}",
                     updated_at=now.isoformat())
                summary.manual += 1
                continue

            result = publisher.publish(video_path, short_name(str(script.get("product_name", ""))), caption)
        except Exception as exc:  # noqa: BLE001
            message = str(exc)[:300]
            _set(sheets, row, status=STATUS_FAILED, error=message, updated_at=now.isoformat())
            summary.failed.append((product_id, platform, message))
            continue

        _set(sheets, row, status=STATUS_PUBLISHED, post_id=result.post_id, post_url=result.url,
             error="", updated_at=now.isoformat())
        summary.published += 1

    return summary
