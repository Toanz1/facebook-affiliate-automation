import shutil
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

from affiliate.config import SCHEDULE_HEADERS, SCHEDULE_TAB, SCRIPTS_HEADERS, SCRIPTS_TAB
from affiliate.publish import run_publish
from affiliate.publishers import PostResult, PublishError
from affiliate.tts import SilentTTS
from tests.fakes import FakeSheets

VN = timezone(timedelta(hours=7))
NOW = datetime(2026, 12, 3, 12, 0, tzinfo=VN)
PAST = (NOW - timedelta(hours=1)).isoformat()
FUTURE = (NOW + timedelta(hours=5)).isoformat()


class RealSilent(SilentTTS):
    """Chỉ để test: coi như giọng thật để đi qua cổng chặn."""

    is_real_voice = True


class FakePublisher:
    platform = "youtube"

    def __init__(self, fail=False):
        self.fail = fail
        self.calls = []

    def publish(self, video, title, description):
        self.calls.append((Path(video).name, title, description))
        if self.fail:
            raise PublishError("quota")
        return PostResult("ID1", "https://youtu.be/ID1")


def sched(pid, platform="youtube", at=PAST, status="PLANNED", attempts=0):
    return {"product_id": pid, "platform": platform, "scheduled_at": at, "status": status,
            "attempts": attempts, "post_id": "", "post_url": "", "error": "", "updated_at": ""}


def script(pid):
    row = {h: "" for h in SCRIPTS_HEADERS}
    row.update(product_id=pid, product_name=f"Sản phẩm {pid}", caption=f"Caption {pid} https://s.shopee.vn/x-{pid}?af=1",
               scenes_json='[{"kind":"hook","text":"Xin chào các bạn."}]', status="VIDEO_READY")
    return row


class PublishTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp, True)

    def sheets(self, schedule_rows, pids=("A", "B")):
        return FakeSheets({
            SCHEDULE_TAB: (SCHEDULE_HEADERS, schedule_rows),
            SCRIPTS_TAB: (SCRIPTS_HEADERS, [script(p) for p in pids]),
            "Products": (["product_id"], [{"product_id": p} for p in pids]),
        })

    def touch_video(self, pid):
        (Path(self.tmp) / f"{pid}.mp4").write_bytes(b"x" * 100)

    def status(self, sheets, index=0):
        return sheets.tabs[SCHEDULE_TAB][1][index]

    def test_publishes_due_and_records_result(self):
        self.touch_video("A")
        sheets, pub = self.sheets([sched("A")]), FakePublisher()
        summary = run_publish(sheets, RealSilent(), {"youtube": pub}, out_dir=self.tmp, now=NOW)
        self.assertEqual(summary.published, 1)
        row = self.status(sheets)
        self.assertEqual((row["status"], row["post_url"], row["attempts"]), ("PUBLISHED", "https://youtu.be/ID1", 1))
        self.assertIn("https://s.shopee.vn/x-A?af=1", pub.calls[0][2])

    def test_future_and_published_untouched(self):
        sheets, pub = self.sheets([sched("A", at=FUTURE), sched("B", status="PUBLISHED")]), FakePublisher()
        summary = run_publish(sheets, RealSilent(), {"youtube": pub}, out_dir=self.tmp, now=NOW)
        self.assertEqual((summary.published, summary.skipped_future, pub.calls), (0, 1, []))
        self.assertEqual(sheets.writes, [])

    def test_claims_before_publish_so_crash_cannot_double_post(self):
        self.touch_video("A")
        sheets = self.sheets([sched("A")])

        class Crash(FakePublisher):
            def publish(inner, *a):
                self.assertEqual(self.status(sheets)["status"], "PUBLISHING")
                raise KeyboardInterrupt

        with self.assertRaises(KeyboardInterrupt):
            run_publish(sheets, RealSilent(), {"youtube": Crash()}, out_dir=self.tmp, now=NOW)
        self.assertEqual(self.status(sheets)["status"], "PUBLISHING")
        again = run_publish(sheets, RealSilent(), {"youtube": FakePublisher()}, out_dir=self.tmp, now=NOW)
        self.assertEqual(again.published, 0)

    def test_failure_retries_then_gives_up(self):
        self.touch_video("A")
        sheets, pub = self.sheets([sched("A")]), FakePublisher(fail=True)
        for _ in range(5):
            run_publish(sheets, RealSilent(), {"youtube": pub}, out_dir=self.tmp, now=NOW)
        row = self.status(sheets)
        self.assertEqual((row["status"], row["attempts"], len(pub.calls)), ("FAILED", 3, 3))
        self.assertIn("quota", row["error"])

    def test_silent_voice_never_published(self):
        self.touch_video("A")
        sheets, pub = self.sheets([sched("A")]), FakePublisher()
        summary = run_publish(sheets, SilentTTS(), {"youtube": pub}, out_dir=self.tmp, now=NOW)
        self.assertEqual((summary.published, pub.calls), (0, []))
        self.assertEqual(self.status(sheets)["status"], "FAILED")

    def test_tiktok_creates_manual_package(self):
        self.touch_video("A")
        sheets = self.sheets([sched("A", platform="tiktok")])
        summary = run_publish(sheets, RealSilent(), {}, {"tiktok": "không có API"}, out_dir=self.tmp, now=NOW)
        self.assertEqual(summary.manual, 1)
        row = self.status(sheets)
        self.assertEqual(row["status"], "MANUAL_REQUIRED")
        folder = Path(self.tmp) / "manual" / "tiktok" / "A"
        self.assertTrue((folder / "A.mp4").exists())
        self.assertIn("https://s.shopee.vn/x-A?af=1", (folder / "caption.txt").read_text(encoding="utf-8"))

    @unittest.skipUnless(shutil.which("ffmpeg"), "cần ffmpeg")
    def test_rebuilds_missing_video(self):
        sheets, pub = self.sheets([sched("A")]), FakePublisher()
        summary = run_publish(sheets, RealSilent(), {"youtube": pub}, out_dir=self.tmp, now=NOW)
        self.assertEqual(summary.published, 1)
        self.assertGreater((Path(self.tmp) / "A.mp4").stat().st_size, 1000)

    def test_dry_run_changes_nothing(self):
        sheets, pub = self.sheets([sched("A")]), FakePublisher()
        run_publish(sheets, RealSilent(), {"youtube": pub}, out_dir=self.tmp, now=NOW, dry_run=True)
        self.assertEqual((sheets.writes, pub.calls), ([], []))


if __name__ == "__main__":
    unittest.main()
