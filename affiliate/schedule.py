"""Lập lịch đăng: mỗi video x mỗi nền tảng nhận một khung giờ trống kế tiếp (giờ Việt Nam).

Chỉ lập lịch cho video có giọng đọc thật (real_voice = YES). Không bao giờ lập trùng
(product_id, platform) đã có trong tab Schedule.
"""

from __future__ import annotations

from datetime import datetime, timedelta

from .config import (
    DEFAULT_PLATFORMS,
    DEFAULT_SLOT_TIMES,
    SCHEDULE_HEADERS,
    SCHEDULE_TAB,
    STATUS_PLANNED,
    STATUS_VIDEO_READY,
    VIDEOS_TAB,
)
from .sheets import SheetsLike


def parse_slots(values: list[str]) -> list[tuple[int, int]]:
    slots = []
    for value in values:
        hour, minute = value.strip().split(":")
        slots.append((int(hour), int(minute)))
    return sorted(slots)


def next_free_slot(taken: set[datetime], now: datetime, slots: list[tuple[int, int]]) -> datetime:
    day = now.replace(hour=0, minute=0, second=0, microsecond=0)
    for offset in range(0, 366):
        for hour, minute in slots:
            candidate = (day + timedelta(days=offset)).replace(hour=hour, minute=minute)
            if candidate > now and candidate not in taken:
                return candidate
    raise RuntimeError("Không tìm được khung giờ trống trong 1 năm tới")


def plan_schedule(
    videos: list[dict],
    schedule: list[dict],
    now: datetime,
    platforms: list[str] | None = None,
    slot_times: list[str] | None = None,
) -> list[list]:
    platforms = [p.strip().lower() for p in (platforms or DEFAULT_PLATFORMS) if p.strip()]
    slots = parse_slots(slot_times or DEFAULT_SLOT_TIMES)

    already = {
        (str(r.get("product_id", "")).strip(), str(r.get("platform", "")).strip().lower())
        for r in schedule
    }
    taken: dict[str, set[datetime]] = {p: set() for p in platforms}
    for record in schedule:
        platform = str(record.get("platform", "")).strip().lower()
        raw = str(record.get("scheduled_at", "")).strip()
        if platform in taken and raw:
            try:
                taken[platform].add(datetime.fromisoformat(raw))
            except ValueError:
                pass

    rows: list[list] = []
    for video in videos:
        if str(video.get("status", "")).strip() != STATUS_VIDEO_READY:
            continue
        if str(video.get("real_voice", "")).strip().upper() != "YES":
            continue
        product_id = str(video.get("product_id", "")).strip()
        for platform in platforms:
            if (product_id, platform) in already:
                continue
            slot = next_free_slot(taken[platform], now, slots)
            taken[platform].add(slot)
            already.add((product_id, platform))
            rows.append(
                [product_id, platform, slot.isoformat(), STATUS_PLANNED, 0, "", "", "", now.isoformat()]
            )
    return rows


def run_schedule(
    sheets: SheetsLike,
    now: datetime,
    platforms: list[str] | None = None,
    slot_times: list[str] | None = None,
) -> int:
    if not sheets.tab_exists(VIDEOS_TAB):
        return 0
    _, videos = sheets.get_records(VIDEOS_TAB)
    schedule: list[dict] = []
    if sheets.tab_exists(SCHEDULE_TAB):
        sheets.ensure_tab(SCHEDULE_TAB, SCHEDULE_HEADERS)
        _, schedule = sheets.get_records(SCHEDULE_TAB)

    rows = plan_schedule(videos, schedule, now, platforms, slot_times)
    if rows:
        sheets.ensure_tab(SCHEDULE_TAB, SCHEDULE_HEADERS)
        sheets.append_rows(SCHEDULE_TAB, rows)
    return len(rows)
