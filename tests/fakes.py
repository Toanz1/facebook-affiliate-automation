"""Google Sheets giả trong bộ nhớ, dùng chung cho các test."""

from affiliate.sheets import SheetSchemaError


class FakeSheets:
    def __init__(self, tabs=None):
        # tabs: {tab: (headers, [records])}; record có thể thiếu _row, sẽ tự gán.
        self.tabs = {}
        for tab, (headers, records) in (tabs or {}).items():
            self.tabs[tab] = (headers, [dict(r) for r in records])
            self._number(tab)
        self.writes = []

    def _number(self, tab):
        for index, record in enumerate(self.tabs[tab][1], start=2):
            record["_row"] = index

    def tab_exists(self, tab):
        return tab in self.tabs

    def get_records(self, tab):
        headers, records = self.tabs.get(tab, ([], []))
        return list(headers), [dict(r) for r in records]

    def ensure_tab(self, tab, headers):
        if tab not in self.tabs:
            self.tabs[tab] = (list(headers), [])
            self.writes.append(("create", tab))
        elif self.tabs[tab][0] != headers:
            raise SheetSchemaError(f"schema khác: {tab}")

    def append_rows(self, tab, rows):
        headers, records = self.tabs[tab]
        for row in rows:
            records.append(dict(zip(headers, row)))
        self._number(tab)
        self.writes.append(("append", tab, len(rows)))

    def update_cell(self, tab, row, header, value):
        headers, records = self.tabs[tab]
        if header not in headers:
            raise SheetSchemaError(f"thiếu cột {header}")
        records[row - 2][header] = value
        self.writes.append(("update", tab, row, header, value))
