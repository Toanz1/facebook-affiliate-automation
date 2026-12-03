import unittest
from datetime import datetime, timedelta, timezone

from affiliate.config import SCHEDULE_TAB, VIDEOS_HEADERS, VIDEOS_TAB
from affiliate.schedule import next_free_slot, parse_slots, plan_schedule, run_schedule
from tests.fakes import FakeSheets

VN = timezone(timedelta(hours=7))
NOW = datetime(2026, 12, 3, 10, 0, tzinfo=VN)
SLOTS = ["11:30", "19:30"]


def video(pid, real="YES", status="VIDEO_READY"):
    return {"product_id": pid, "real_voice": real, "status": status}


class ScheduleTests(unittest.TestCase):
    def test_slots_sorted(self):
        self.assertEqual(parse_slots(["19:30", "11:30"]), [(11, 30), (19, 30)])

    def test_next_free_slot_skips_taken_and_past(self):
        taken = {NOW.replace(hour=11, minute=30)}
        self.assertEqual(next_free_slot(taken, NOW, parse_slots(SLOTS)), NOW.replace(hour=19, minute=30))
        late = NOW.replace(hour=20)
        self.assertEqual(
            next_free_slot(set(), late, parse_slots(SLOTS)),
            (late + timedelta(days=1)).replace(hour=11, minute=30),
        )

    def test_one_slot_per_video_per_platform(self):
        rows = plan_schedule([video("A"), video("B"), video("C")], [], NOW, ["youtube", "facebook"], SLOTS)
        self.assertEqual(len(rows), 6)
        for platform in ("youtube", "facebook"):
            times = [r[2] for r in rows if r[1] == platform]
            self.assertEqual(len(times), len(set(times)))
        self.assertTrue(all(r[3] == "PLANNED" and r[4] == 0 for r in rows))

    def test_only_real_voice_ready_videos(self):
        rows = plan_schedule(
            [video("A", real="NO"), video("B", status="VIDEO_FAILED"), video("C")],
            [], NOW, ["youtube"], SLOTS,
        )
        self.assertEqual([r[0] for r in rows], ["C"])

    def test_no_duplicates_and_respects_taken(self):
        existing = [{"product_id": "A", "platform": "youtube", "scheduled_at": NOW.replace(hour=11, minute=30).isoformat()}]
        rows = plan_schedule([video("A"), video("B")], existing, NOW, ["youtube"], SLOTS)
        self.assertEqual([r[0] for r in rows], ["B"])
        self.assertEqual(rows[0][2], NOW.replace(hour=19, minute=30).isoformat())

    def test_run_schedule_writes_only_schedule_tab(self):
        sheets = FakeSheets({VIDEOS_TAB: (VIDEOS_HEADERS, [video("A")])})
        self.assertEqual(run_schedule(sheets, NOW, ["youtube"], SLOTS), 1)
        self.assertEqual(run_schedule(sheets, NOW, ["youtube"], SLOTS), 0)
        self.assertEqual(len(sheets.tabs[SCHEDULE_TAB][1]), 1)
        self.assertEqual({w[1] for w in sheets.writes}, {SCHEDULE_TAB})


if __name__ == "__main__":
    unittest.main()
