"""Giai đoạn 2: tab Scripts (đã duyệt) -> giọng đọc + video 9:16 -> tab Videos.

Quy tắc duyệt:
- APPROVED (người dùng tự đặt) luôn được dựng.
- SCRIPT_DRAFT (không có cờ rủi ro) được dựng khi auto=True.
- NEEDS_REVIEW KHÔNG BAO GIỜ được dựng tự động, phải đổi tay sang APPROVED.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path

from .config import (
    DEFAULT_VIDEO_LIMIT,
    OUTPUT_DIR,
    PRODUCTS_TAB,
    SCRIPTS_HEADERS,
    SCRIPTS_TAB,
    STATUS_APPROVED,
    STATUS_SCRIPT_DRAFT,
    STATUS_VIDEO_FAILED,
    STATUS_VIDEO_READY,
    VIDEOS_HEADERS,
    VIDEOS_TAB,
    VN_UTC_OFFSET_HOURS,
)
from .content import short_name
from .media import fetch_media
from .sheets import SheetsLike
from .tts import TTS
from .video import build_video

RETRY_STATUSES = {STATUS_VIDEO_FAILED}


def render_for_record(record: dict, product_record: dict, tts: TTS, out_dir: Path):
    """Dựng video cho một dòng Scripts. Dùng chung cho bước dựng và bước đăng (dựng lại khi thiếu file)."""
    product_id = str(record.get("product_id", "")).strip()
    scenes = json.loads(record.get("scenes_json") or "[]")
    media = fetch_media(product_record, Path(out_dir) / ".media" / product_id)
    return build_video(
        product_id=product_id,
        title=short_name(str(record.get("product_name", ""))),
        scenes=scenes,
        tts=tts,
        out_path=Path(out_dir) / f"{product_id}.mp4",
        media=media,
    )


@dataclass
class VideoRunSummary:
    built: int = 0
    failed: list[tuple[str, str]] = field(default_factory=list)
    skipped_needs_review: int = 0
    files: list[Path] = field(default_factory=list)


def eligible_statuses(auto: bool) -> set[str]:
    statuses = {STATUS_APPROVED} | RETRY_STATUSES
    if auto:
        statuses.add(STATUS_SCRIPT_DRAFT)
    return statuses


def run_videos(
    sheets: SheetsLike,
    tts: TTS,
    out_dir: str | Path = OUTPUT_DIR,
    limit: int = DEFAULT_VIDEO_LIMIT,
    auto: bool = True,
    now: datetime | None = None,
) -> VideoRunSummary:
    now = now or datetime.now(timezone(timedelta(hours=VN_UTC_OFFSET_HOURS)))
    summary = VideoRunSummary()
    out_dir = Path(out_dir)

    if not sheets.tab_exists(SCRIPTS_TAB):
        return summary
    sheets.ensure_tab(SCRIPTS_TAB, SCRIPTS_HEADERS)
    _, scripts = sheets.get_records(SCRIPTS_TAB)
    _, products = sheets.get_records(PRODUCTS_TAB)
    product_by_id = {str(p.get("product_id", "")).strip(): p for p in products}

    wanted = eligible_statuses(auto)
    summary.skipped_needs_review = sum(
        1 for r in scripts if str(r.get("status", "")).strip() == "NEEDS_REVIEW"
    )
    todo = [r for r in scripts if str(r.get("status", "")).strip() in wanted][: max(0, limit)]
    if not todo:
        return summary

    sheets.ensure_tab(VIDEOS_TAB, VIDEOS_HEADERS)

    for record in todo:
        product_id = str(record.get("product_id", "")).strip()
        row = int(record["_row"])
        try:
            video = render_for_record(record, product_by_id.get(product_id, {}), tts, out_dir)
        except Exception as exc:  # noqa: BLE001 - một video lỗi không làm hỏng cả lượt
            summary.failed.append((product_id, str(exc)[:300]))
            sheets.update_cell(SCRIPTS_TAB, row, "status", STATUS_VIDEO_FAILED)
            continue

        sheets.append_rows(
            VIDEOS_TAB,
            [
                [
                    product_id,
                    video.path.name,
                    video.duration,
                    video.voice,
                    "YES" if video.real_voice else "NO",
                    video.background,
                    STATUS_VIDEO_READY,
                    now.isoformat(),
                ]
            ],
        )
        sheets.update_cell(SCRIPTS_TAB, row, "status", STATUS_VIDEO_READY)
        summary.built += 1
        summary.files.append(video.path)

    return summary
