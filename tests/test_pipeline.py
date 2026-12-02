import unittest
from datetime import datetime, timedelta, timezone

from affiliate.config import SCRIPTS_HEADERS, SCRIPTS_TAB
from affiliate.pipeline import run_scripts
from affiliate.sheets import SheetSchemaError

NOW = datetime(2026, 12, 2, 8, 15, tzinfo=timezone(timedelta(hours=7)))


class FakeSheets:
    """Giả lập Google Sheets trong bộ nhớ, ghi lại mọi thao tác ghi."""

    def __init__(self, products, scripts_headers=None, scripts_rows=None):
        self.tabs = {"Products": ([], products)}
        if scripts_headers is not None:
            records = [dict(zip(scripts_headers, row)) for row in (scripts_rows or [])]
            self.tabs[SCRIPTS_TAB] = (scripts_headers, records)
        self.writes = []

    def tab_exists(self, tab):
        return tab in self.tabs

    def get_records(self, tab):
        return self.tabs.get(tab, ([], []))

    def ensure_tab(self, tab, headers):
        if tab not in self.tabs:
            self.tabs[tab] = (headers, [])
            self.writes.append(("create", tab))
        elif self.tabs[tab][0] != headers:
            raise SheetSchemaError("schema khác")

    def append_rows(self, tab, rows):
        headers, records = self.tabs[tab]
        for row in rows:
            records.append(dict(zip(headers, row)))
        self.writes.append(("append", tab, len(rows)))


def product(pid, **extra):
    base = {
        "product_id": pid,
        "product_name": f"Sản phẩm {pid}",
        "affiliate_url": f"https://s.shopee.vn/fixture-{pid}?af_id=1",
        "description": "Mô tả ngắn gọn về sản phẩm.",
        "price": "120000",
        "status": "READY",
        "approved": "YES",
        "_row": 2,
    }
    base.update(extra)
    return base


class PipelineTests(unittest.TestCase):
    def test_writes_only_scripts_tab_and_keeps_urls(self):
        sheets = FakeSheets([product("A"), product("B")])
        summary = run_scripts(sheets, limit=5, now=NOW)

        self.assertEqual(summary.written, 2)
        self.assertEqual(len(sheets.tabs["Products"][1]), 2)
        self.assertTrue(all(w[1] == SCRIPTS_TAB for w in sheets.writes))

        _, rows = sheets.tabs[SCRIPTS_TAB]
        urls = {r["affiliate_url"] for r in rows}
        self.assertEqual(
            urls, {"https://s.shopee.vn/fixture-A?af_id=1", "https://s.shopee.vn/fixture-B?af_id=1"}
        )
        self.assertTrue(all(r["created_at"].startswith("2026-12-02T08:15") for r in rows))

    def test_only_approved_and_ready(self):
        sheets = FakeSheets(
            [
                product("OK"),
                product("NOAPP", approved="NO"),
                product("DRAFT", status="PAUSED"),
                product("DONE", status="DRAFTED"),
            ]
        )
        summary = run_scripts(sheets, now=NOW)
        ids = {r["product_id"] for r in sheets.tabs[SCRIPTS_TAB][1]}
        self.assertEqual(ids, {"OK", "DONE"})
        self.assertEqual(summary.skipped_not_ready, 2)

    def test_idempotent_second_run(self):
        sheets = FakeSheets([product("A")])
        first = run_scripts(sheets, now=NOW)
        second = run_scripts(sheets, now=NOW)
        self.assertEqual((first.written, second.written), (1, 0))
        self.assertEqual(second.skipped_existing, 1)
        self.assertEqual(len(sheets.tabs[SCRIPTS_TAB][1]), 1)

    def test_limit_picks_highest_score(self):
        strong = product("STRONG", commission_rate="12%", rating="4.9", sold_count="20k")
        weak = product("WEAK", commission_rate="1%", rating="3.6", sold_count="3")
        sheets = FakeSheets([weak, strong])
        run_scripts(sheets, limit=1, now=NOW)
        ids = [r["product_id"] for r in sheets.tabs[SCRIPTS_TAB][1]]
        self.assertEqual(ids, ["STRONG"])

    def test_dry_run_writes_nothing(self):
        sheets = FakeSheets([product("A")])
        summary = run_scripts(sheets, dry_run=True, now=NOW)
        self.assertEqual(len(summary.items), 1)
        self.assertEqual(summary.written, 0)
        self.assertEqual(sheets.writes, [])
        self.assertNotIn(SCRIPTS_TAB, sheets.tabs)

    def test_invalid_products_skipped_and_reported(self):
        sheets = FakeSheets(
            [product("A"), product("BAD", affiliate_url="https://example.com/x")]
        )
        summary = run_scripts(sheets, now=NOW)
        self.assertEqual(summary.written, 1)
        self.assertEqual([label for label, _ in summary.invalid], ["BAD"])

    def test_risky_description_marked_needs_review(self):
        sheets = FakeSheets([product("R", description="Giảm cân 100% cam kết")])
        summary = run_scripts(sheets, now=NOW)
        self.assertEqual(summary.needs_review, 1)
        self.assertEqual(sheets.tabs[SCRIPTS_TAB][1][0]["status"], "NEEDS_REVIEW")

    def test_existing_tab_with_wrong_headers_is_not_overwritten(self):
        sheets = FakeSheets([product("A")], scripts_headers=["a", "b"], scripts_rows=[["x", "y"]])
        with self.assertRaises(SheetSchemaError):
            run_scripts(sheets, now=NOW)
        self.assertEqual(sheets.tabs[SCRIPTS_TAB][1], [{"a": "x", "b": "y"}])
        self.assertEqual(sheets.writes, [])

    def test_row_matches_schema_width(self):
        sheets = FakeSheets([product("A")])
        run_scripts(sheets, now=NOW)
        record = sheets.tabs[SCRIPTS_TAB][1][0]
        self.assertEqual(list(record.keys()), SCRIPTS_HEADERS)


if __name__ == "__main__":
    unittest.main()
