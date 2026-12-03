"""Chạy xuyên suốt: Products -> Scripts -> Videos -> Schedule -> đăng -> Metrics -> báo cáo."""

import shutil
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

from affiliate.analysis import build_report
from affiliate.config import (
    METRICS_TAB, SCHEDULE_TAB, SCRIPTS_TAB, VIDEOS_TAB,
)
from affiliate.metrics import import_report
from affiliate.pipeline import run_scripts
from affiliate.publish import run_publish
from affiliate.schedule import run_schedule
from affiliate.videos import run_videos
from tests.fakes import FakeSheets
from tests.test_publish import FakePublisher, RealSilent

VN = timezone(timedelta(hours=7))
URL = "https://s.shopee.vn/fixture-E2E?af_id=111&utm_source=an_acc"


@unittest.skipUnless(shutil.which("ffmpeg"), "cần ffmpeg")
class EndToEndTests(unittest.TestCase):
    def test_full_chain(self):
        out = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, out, True)
        morning = datetime(2026, 12, 3, 8, 30, tzinfo=VN)

        products = [{
            "product_id": "E2E", "product_name": "Bình giữ nhiệt 500ml", "affiliate_url": URL,
            "description": "Giữ nhiệt tốt, nắp kín, dễ vệ sinh.", "price": "199000", "commission_rate": "8%",
            "category": "Gia dụng", "status": "READY", "approved": "YES",
        }]
        sheets = FakeSheets({"Products": (list(products[0]), products)})
        tts = RealSilent()

        self.assertEqual(run_scripts(sheets, now=morning).written, 1)
        self.assertEqual(run_videos(sheets, tts, out, now=morning).built, 1)
        self.assertEqual(run_schedule(sheets, morning, ["youtube", "tiktok"], ["11:30", "19:30"]), 2)

        publisher = FakePublisher()
        noon = datetime(2026, 12, 3, 11, 45, tzinfo=VN)
        summary = run_publish(sheets, tts, {"youtube": publisher}, {"tiktok": "không có API"}, out, noon)
        self.assertEqual((summary.published, summary.manual), (1, 1))

        # Link affiliate đến tay nền tảng nguyên văn, kèm câu công khai.
        caption = publisher.calls[0][2]
        self.assertIn(URL, caption)
        self.assertIn("liên kết tiếp thị liên kết", caption)

        # Chạy lại cả chuỗi: không tạo trùng gì.
        run_scripts(sheets, now=noon)
        run_videos(sheets, tts, out, now=noon)
        run_schedule(sheets, noon, ["youtube", "tiktok"], ["11:30", "19:30"])
        again = run_publish(sheets, tts, {"youtube": publisher}, {"tiktok": "x"}, out, noon)
        self.assertEqual((again.published, again.manual, len(publisher.calls)), (0, 0, 1))
        self.assertEqual(len(sheets.tabs[SCRIPTS_TAB][1]), 1)
        self.assertEqual(len(sheets.tabs[VIDEOS_TAB][1]), 1)
        self.assertEqual(len(sheets.tabs[SCHEDULE_TAB][1]), 2)

        # Báo cáo từ số liệu thật nhập vào.
        csv_path = Path(out) / "r.csv"
        csv_path.write_text("product_id,date,clicks,orders,commission\nE2E,2026-12-03,50,2,30000\n", encoding="utf-8")
        import_report(sheets, csv_path, "shopee", noon)
        report = build_report(
            sheets.get_records(METRICS_TAB)[1], sheets.get_records("Products")[1],
            sheets.get_records(SCRIPTS_TAB)[1], sheets.get_records(SCHEDULE_TAB)[1], noon,
        )
        self.assertEqual((report.totals["orders"], report.totals["commission"], report.totals["published"]), (2, 30000, 1))
        self.assertIn("Cần đăng tay tiktok/E2E", report.markdown)

        # Tab Products không bị sửa ở bất kỳ bước nào.
        self.assertFalse([w for w in sheets.writes if "Products" in w])


if __name__ == "__main__":
    unittest.main()
