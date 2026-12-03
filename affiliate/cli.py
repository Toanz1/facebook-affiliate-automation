"""Dòng lệnh.

  python -m affiliate scripts [--limit 5] [--dry-run]   # đọc/ghi Google Sheets
  python -m affiliate preview products.csv [--limit 5]  # chạy thử cục bộ, không cần Google
  python -m affiliate videos [--limit 3] [--tts edge|silent] [--manual]  # dựng video từ tab Scripts
  python -m affiliate schedule                           # lập lịch đăng cho video đã dựng
  python -m affiliate publish [--tts edge]               # đăng các bài đã đến giờ
"""

from __future__ import annotations

import argparse
import csv
import json
import sys

from .config import DEFAULT_DAILY_LIMIT, DEFAULT_VIDEO_LIMIT, OUTPUT_DIR
from .pipeline import RunSummary, plan, run_scripts, to_row


def _print_summary(summary: RunSummary) -> None:
    mode = "CHẠY THỬ (không ghi)" if summary.dry_run else "ĐÃ GHI"
    print(f"[{mode}] ứng viên hợp lệ: {summary.candidates}")
    print(f"  chưa duyệt/chưa sẵn sàng: {summary.skipped_not_ready}")
    print(f"  đã có kịch bản: {summary.skipped_existing}")
    print(f"  chọn tạo kịch bản: {len(summary.items)} (cần duyệt thủ công: {summary.needs_review})")
    if not summary.dry_run:
        print(f"  đã ghi vào tab Scripts: {summary.written}")

    for label, problems in summary.invalid:
        message = f"Bỏ qua sản phẩm {label}: {', '.join(problems)}"
        print(f"::warning::{message}")

    for item in summary.items:
        flags = f" | cờ: {'; '.join(item.content.flags)}" if item.content.flags else ""
        print(
            f"  - {item.product.product_id} | điểm {item.score.score} | "
            f"~{item.content.est_seconds}s | {item.status}{flags}"
        )


def _read_csv(path: str) -> list[dict]:
    with open(path, newline="", encoding="utf-8-sig") as handle:
        rows = []
        for index, row in enumerate(csv.DictReader(handle), start=2):
            row = {(k or "").strip(): (v or "") for k, v in row.items()}
            row["_row"] = index
            rows.append(row)
        return rows


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="affiliate")
    sub = parser.add_subparsers(dest="command", required=True)

    scripts = sub.add_parser("scripts", help="tạo kịch bản từ tab Products, ghi vào tab Scripts")
    scripts.add_argument("--limit", type=int, default=DEFAULT_DAILY_LIMIT)
    scripts.add_argument("--dry-run", action="store_true")

    preview = sub.add_parser("preview", help="chạy thử trên file CSV, in JSON")
    preview.add_argument("csv_path")
    preview.add_argument("--limit", type=int, default=DEFAULT_DAILY_LIMIT)

    videos = sub.add_parser("videos", help="dựng video 9:16 từ tab Scripts, ghi tab Videos")
    videos.add_argument("--limit", type=int, default=DEFAULT_VIDEO_LIMIT)
    videos.add_argument("--tts", choices=["edge", "silent"], default="edge")
    videos.add_argument("--out", default=OUTPUT_DIR)
    videos.add_argument(
        "--manual", action="store_true", help="chỉ dựng dòng APPROVED, bỏ qua SCRIPT_DRAFT"
    )

    sub.add_parser("schedule", help="lập lịch đăng vào tab Schedule")
    publish = sub.add_parser("publish", help="đăng các bài đã đến giờ")
    publish.add_argument("--tts", choices=["edge", "silent"], default="edge")
    publish.add_argument("--out", default=OUTPUT_DIR)
    publish.add_argument("--dry-run", action="store_true")

    args = parser.parse_args(argv)

    if args.command == "schedule":
        import os
        from datetime import datetime, timedelta, timezone

        from .config import DEFAULT_PLATFORMS, DEFAULT_SLOT_TIMES, VN_UTC_OFFSET_HOURS
        from .schedule import run_schedule
        from .sheets import SheetsClient

        platforms = os.environ.get("PLATFORMS", ",".join(DEFAULT_PLATFORMS)).split(",")
        slots = os.environ.get("SLOT_TIMES", ",".join(DEFAULT_SLOT_TIMES)).split(",")
        now = datetime.now(timezone(timedelta(hours=VN_UTC_OFFSET_HOURS)))
        count = run_schedule(SheetsClient.from_env(), now, platforms, slots)
        print(f"Đã lập lịch {count} bài đăng.")
        return 0

    if args.command == "publish":
        import os

        from .config import DEFAULT_PLATFORMS
        from .publish import run_publish
        from .publishers import build_publishers
        from .sheets import SheetsClient
        from .tts import get_provider

        platforms = [p.strip() for p in os.environ.get("PLATFORMS", ",".join(DEFAULT_PLATFORMS)).split(",")]
        publishers, unavailable = build_publishers(platforms)
        for platform, reason in unavailable.items():
            print(f"::notice::{platform}: {reason}")
        result = run_publish(
            SheetsClient.from_env(),
            get_provider(args.tts),
            publishers,
            unavailable,
            out_dir=args.out,
            dry_run=args.dry_run,
        )
        print(f"Đã đăng {result.published}, gói đăng tay {result.manual}, lỗi {len(result.failed)}.")
        for product_id, platform, error in result.failed:
            print(f"::error::{platform}/{product_id}: {error}")
        return 1 if result.failed and not (result.published or result.manual) else 0

    if args.command == "videos":
        from .sheets import SheetsClient
        from .tts import get_provider
        from .videos import run_videos

        result = run_videos(
            SheetsClient.from_env(),
            get_provider(args.tts),
            out_dir=args.out,
            limit=args.limit,
            auto=not args.manual,
        )
        print(f"Đã dựng {result.built} video, bỏ qua {result.skipped_needs_review} kịch bản cần duyệt.")
        for product_id, error in result.failed:
            print(f"::warning::Video {product_id} lỗi: {error}")
        return 1 if result.failed and not result.built else 0

    if args.command == "scripts":
        from .sheets import SheetsClient

        summary = run_scripts(SheetsClient.from_env(), limit=args.limit, dry_run=args.dry_run)
        _print_summary(summary)
        return 0

    items, summary = plan(_read_csv(args.csv_path), set(), args.limit)
    summary.items = items
    _print_summary(summary)
    from datetime import datetime

    now = datetime.now()
    print(json.dumps([to_row(item, now) for item in items], ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
