import csv
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

from affiliate.analysis import aggregate, build_report, find_problems
from affiliate.config import METRICS_HEADERS, METRICS_TAB, SCHEDULE_HEADERS, SCHEDULE_TAB
from affiliate.metrics import collect_youtube_metrics, import_report, map_columns
from tests.fakes import FakeSheets
from tests.test_publishers import FakeHttp, ok

VN = timezone(timedelta(hours=7))
NOW = datetime(2026, 12, 4, 8, 0, tzinfo=VN)


def write_csv(path, rows):
    with open(path, "w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle)
        writer.writerows(rows)


class ImportTests(unittest.TestCase):
    def test_vietnamese_headers_mapped(self):
        mapping = map_columns(["Mã sản phẩm", "Ngày", "Lượt click", "Số đơn hàng", "Hoa hồng"])
        self.assertEqual(set(mapping), {"product_id", "date", "clicks", "orders", "commission_vnd"})

    def test_import_and_dedupe(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "r.csv"
            write_csv(path, [["Mã sản phẩm", "Ngày", "Lượt click", "Số đơn hàng", "Hoa hồng"],
                             ["P1", "2026-12-03", "120", "4", "52.000đ"],
                             ["P2", "2026-12-03", "30", "0", "0"],
                             ["", "2026-12-03", "1", "1", "1"]])
            sheets = FakeSheets()
            first = import_report(sheets, path, "shopee", NOW)
            second = import_report(sheets, path, "shopee", NOW)
        self.assertEqual((first.added, first.duplicates, len(first.errors)), (2, 0, 1))
        self.assertEqual((second.added, second.duplicates), (0, 2))
        row = sheets.tabs[METRICS_TAB][1][0]
        self.assertEqual((row["clicks"], row["orders"], row["commission_vnd"], row["source"]), (120, 4, 52000, "shopee"))
        self.assertEqual(row["views"], "")

    def test_missing_required_columns(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "r.csv"
            write_csv(path, [["a", "b"], ["1", "2"]])
            result = import_report(FakeSheets(), path, "x", NOW)
        self.assertEqual(result.added, 0)
        self.assertTrue(result.errors)


class YouTubeMetricsTests(unittest.TestCase):
    def schedule(self):
        base = dict(scheduled_at="", attempts=1, post_url="", error="", updated_at="")
        return [dict(base, product_id="P1", platform="youtube", status="PUBLISHED", post_id="V1"),
                dict(base, product_id="P2", platform="facebook", status="PUBLISHED", post_id="F1"),
                dict(base, product_id="P3", platform="youtube", status="FAILED", post_id="")]

    def test_collects_once_per_day(self):
        import os
        from unittest import mock

        sheets = FakeSheets({SCHEDULE_TAB: (SCHEDULE_HEADERS, self.schedule())})
        body = {"items": [{"id": "V1", "statistics": {"viewCount": "1500", "likeCount": "40"}}]}
        with mock.patch.dict(os.environ, {"YT_API_KEY": "k"}, clear=True):
            http = FakeHttp([ok(body)])
            self.assertEqual(collect_youtube_metrics(sheets, http, NOW), 1)
            self.assertEqual(collect_youtube_metrics(sheets, FakeHttp([ok(body)]), NOW), 0)
        row = sheets.tabs[METRICS_TAB][1][0]
        self.assertEqual((row["product_id"], row["views"], row["likes"], row["clicks"]), ("P1", 1500, 40, ""))
        self.assertIn("id=V1", http.calls[0]["url"])


class AnalysisTests(unittest.TestCase):
    PRODUCTS = [
        {"product_id": "P1", "product_name": "Bình", "category": "Gia dụng", "status": "DRAFTED", "approved": "YES",
         "affiliate_url": "https://s.shopee.vn/f1", "commission_rate": "8%"},
        {"product_id": "P9", "product_name": "Nồi", "category": "Gia dụng", "status": "READY", "approved": "YES",
         "affiliate_url": "https://s.shopee.vn/f9", "commission_rate": "8%", "rating": "4.8"},
        {"product_id": "P8", "product_name": "Ốp", "category": "Phụ kiện", "status": "READY", "approved": "YES",
         "affiliate_url": "https://s.shopee.vn/f8", "commission_rate": "8%", "rating": "4.8"},
        {"product_id": "P7", "product_name": "Chưa duyệt", "category": "Gia dụng", "status": "READY", "approved": "NO",
         "affiliate_url": "https://s.shopee.vn/f7"},
    ]

    def metrics(self):
        return [
            {"date": "2026-12-03", "product_id": "P1", "platform": "youtube", "views": 1000, "likes": 20, "collected_at": "t1"},
            {"date": "2026-12-04", "product_id": "P1", "platform": "youtube", "views": 1500, "likes": 30, "collected_at": "t2"},
            {"date": "2026-12-03", "product_id": "P1", "clicks": 60, "orders": 3, "commission_vnd": 45000, "source": "shopee"},
        ]

    def test_latest_views_not_summed_across_days(self):
        stats = aggregate(self.metrics(), self.PRODUCTS)[0]
        self.assertEqual((stats.views, stats.clicks, stats.orders, stats.commission), (1500, 60, 3, 45000))
        self.assertAlmostEqual(stats.ctr, 4.0)
        self.assertAlmostEqual(stats.conversion, 5.0)

    def test_missing_data_stays_missing(self):
        stats = aggregate([{"product_id": "P1", "platform": "youtube", "views": 100, "collected_at": "t"}], self.PRODUCTS)[0]
        self.assertIsNone(stats.ctr)
        self.assertIsNone(stats.conversion)

    def test_recommendations_boost_proven_category_and_skip_done(self):
        report = build_report(self.metrics(), self.PRODUCTS, [{"product_id": "P1"}], [], NOW)
        ids = [p.product_id for p, _, _ in report.recommendations]
        self.assertEqual(ids, ["P9", "P8"])
        self.assertIn("đã có 3 đơn thật", report.recommendations[0][2])
        self.assertNotIn("P7", ids)

    def test_empty_report_has_no_invented_numbers(self):
        report = build_report([], [], [], [], NOW)
        self.assertIn("Chưa có số liệu", report.markdown)
        self.assertEqual(report.totals["commission"], 0)

    def test_problems_listed(self):
        schedule = [{"product_id": "A", "platform": "youtube", "status": "FAILED", "attempts": 3, "error": "quota"},
                    {"product_id": "B", "platform": "youtube", "status": "PUBLISHING"},
                    {"product_id": "C", "platform": "tiktok", "status": "MANUAL_REQUIRED", "error": "gói"},
                    {"product_id": "D", "platform": "youtube", "status": "PUBLISHED"}]
        problems = find_problems(schedule)
        self.assertEqual(len(problems), 3)
        self.assertIn("quota", problems[0])


if __name__ == "__main__":
    unittest.main()
