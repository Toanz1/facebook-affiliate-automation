import json
import shutil
import tempfile
import unittest
from pathlib import Path

from affiliate.config import SCRIPTS_HEADERS, SCRIPTS_TAB, VIDEOS_TAB
from affiliate.media import fetch_media, has_rights
from affiliate.tts import SilentTTS
from affiliate.video import VideoError, build_video, wrap_subtitle
from affiliate.videos import eligible_statuses, run_videos
from tests.fakes import FakeSheets
from tests.test_scoring import make  # noqa: F401

HAVE_FFMPEG = bool(shutil.which("ffmpeg") and shutil.which("ffprobe"))
SCENES = [
    {"kind": "hook", "text": "Bạn đang tìm bình giữ nhiệt? Xem nhanh nhé."},
    {"kind": "disclosure", "text": "Đây là liên kết tiếp thị liên kết."},
]


def script_row(pid, status, scenes=None):
    row = {h: "" for h in SCRIPTS_HEADERS}
    row.update(
        product_id=pid,
        product_name=f"Sản phẩm {pid}",
        affiliate_url=f"https://s.shopee.vn/fixture-{pid}",
        scenes_json=json.dumps(SCENES if scenes is None else scenes, ensure_ascii=False),
        status=status,
    )
    return row


class HelperTests(unittest.TestCase):
    def test_wrap_subtitle(self):
        wrapped = wrap_subtitle("một hai ba bốn năm sáu bảy tám chín mười mười một mười hai", 20)
        self.assertTrue(all(len(line) <= 20 for line in wrapped.splitlines()))

    def test_eligible_statuses(self):
        self.assertNotIn("NEEDS_REVIEW", eligible_statuses(True))
        self.assertNotIn("SCRIPT_DRAFT", eligible_statuses(False))
        self.assertIn("APPROVED", eligible_statuses(False))

    def test_media_requires_explicit_rights(self):
        self.assertFalse(has_rights({"media_url": "https://x/y.jpg"}))
        self.assertFalse(has_rights({"media_rights": "YES"}))
        self.assertTrue(has_rights({"media_url": "https://x/y.jpg", "media_rights": "yes"}))
        with tempfile.TemporaryDirectory() as tmp:
            self.assertIsNone(fetch_media({"media_url": "https://x/y.jpg"}, Path(tmp)))
            self.assertIsNone(
                fetch_media({"media_url": "http://x/y.jpg", "media_rights": "YES"}, Path(tmp))
            )


@unittest.skipUnless(HAVE_FFMPEG, "cần ffmpeg")
class RenderTests(unittest.TestCase):
    def test_renders_vertical_video(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "a.mp4"
            video = build_video("A", "Bình giữ nhiệt", SCENES, SilentTTS(), out)
            self.assertTrue(out.exists() and out.stat().st_size > 1000)
            self.assertGreater(video.duration, 3)
            self.assertFalse(video.real_voice)
            self.assertEqual(video.background, "solid")
            self.assertFalse(any(Path(tmp).glob(".work_*")))

    def test_empty_scenes_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(VideoError):
                build_video("A", "t", [], SilentTTS(), Path(tmp) / "a.mp4")


@unittest.skipUnless(HAVE_FFMPEG, "cần ffmpeg")
class VideoPipelineTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp, True)

    def sheets(self, rows):
        return FakeSheets(
            {
                "Products": (["product_id"], [{"product_id": r["product_id"]} for r in rows]),
                SCRIPTS_TAB: (SCRIPTS_HEADERS, rows),
            }
        )

    def test_builds_only_eligible_and_marks_status(self):
        sheets = self.sheets(
            [
                script_row("A", "SCRIPT_DRAFT"),
                script_row("B", "NEEDS_REVIEW"),
                script_row("C", "APPROVED"),
                script_row("D", "VIDEO_READY"),
            ]
        )
        summary = run_videos(sheets, SilentTTS(), self.tmp, limit=5)
        self.assertEqual(summary.built, 2)
        self.assertEqual(summary.skipped_needs_review, 1)
        statuses = {r["product_id"]: r["status"] for r in sheets.tabs[SCRIPTS_TAB][1]}
        self.assertEqual(statuses, {"A": "VIDEO_READY", "B": "NEEDS_REVIEW", "C": "VIDEO_READY", "D": "VIDEO_READY"})
        self.assertEqual(len(sheets.tabs[VIDEOS_TAB][1]), 2)
        self.assertTrue((Path(self.tmp) / "A.mp4").exists())
        self.assertFalse((Path(self.tmp) / "B.mp4").exists())

    def test_manual_mode_skips_drafts(self):
        sheets = self.sheets([script_row("A", "SCRIPT_DRAFT")])
        self.assertEqual(run_videos(sheets, SilentTTS(), self.tmp, auto=False).built, 0)

    def test_failure_isolated_and_retried_later(self):
        sheets = self.sheets([script_row("BAD", "APPROVED", scenes=[]), script_row("OK", "APPROVED")])
        summary = run_videos(sheets, SilentTTS(), self.tmp)
        self.assertEqual(summary.built, 1)
        self.assertEqual([pid for pid, _ in summary.failed], ["BAD"])
        statuses = {r["product_id"]: r["status"] for r in sheets.tabs[SCRIPTS_TAB][1]}
        self.assertEqual(statuses["BAD"], "VIDEO_FAILED")
        self.assertIn("VIDEO_FAILED", eligible_statuses(True))

    def test_never_touches_products_tab(self):
        sheets = self.sheets([script_row("A", "APPROVED")])
        run_videos(sheets, SilentTTS(), self.tmp)
        self.assertFalse([w for w in sheets.writes if "Products" in w])


if __name__ == "__main__":
    unittest.main()
