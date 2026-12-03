"""Truy cập Google Sheets bằng thông tin xác thực mặc định (Workload Identity trên GitHub Actions).

Không có mật khẩu hay khóa nào nằm trong mã nguồn.
"""

from __future__ import annotations

import os
from typing import Protocol

SCOPES = ["https://www.googleapis.com/auth/spreadsheets"]


class SheetSchemaError(RuntimeError):
    """Tab đã tồn tại nhưng hàng tiêu đề không khớp schema mong đợi."""


class SheetsLike(Protocol):
    def tab_exists(self, tab: str) -> bool: ...

    def get_records(self, tab: str) -> tuple[list[str], list[dict]]: ...

    def ensure_tab(self, tab: str, headers: list[str]) -> None: ...

    def append_rows(self, tab: str, rows: list[list]) -> None: ...

    def update_cell(self, tab: str, row: int, header: str, value) -> None: ...


def column_letter(number: int) -> str:
    result = ""
    while number:
        number, remainder = divmod(number - 1, 26)
        result = chr(65 + remainder) + result
    return result


class SheetsClient:
    def __init__(self, sheet_id: str, service=None):
        self.sheet_id = sheet_id
        if service is None:
            import google.auth
            from googleapiclient.discovery import build

            credentials, _ = google.auth.default(scopes=SCOPES)
            service = build("sheets", "v4", credentials=credentials, cache_discovery=False)
        self.service = service

    @classmethod
    def from_env(cls) -> "SheetsClient":
        sheet_id = os.environ.get("GOOGLE_SHEET_ID", "").strip()
        if not sheet_id:
            raise RuntimeError("Thiếu biến môi trường GOOGLE_SHEET_ID")
        return cls(sheet_id)

    def tab_exists(self, tab: str) -> bool:
        meta = (
            self.service.spreadsheets()
            .get(spreadsheetId=self.sheet_id, fields="sheets.properties.title")
            .execute()
        )
        titles = {s["properties"]["title"] for s in meta.get("sheets", [])}
        return tab in titles

    def get_records(self, tab: str) -> tuple[list[str], list[dict]]:
        result = (
            self.service.spreadsheets()
            .values()
            .get(spreadsheetId=self.sheet_id, range=f"'{tab}'!A1:ZZ")
            .execute()
        )
        values = result.get("values", [])
        if not values:
            return [], []

        headers = [str(h).strip() for h in values[0]]
        records = []
        for row_index, row in enumerate(values[1:], start=2):
            item = {
                header: row[i] if i < len(row) else ""
                for i, header in enumerate(headers)
                if header
            }
            item["_row"] = row_index
            records.append(item)
        return headers, records

    def ensure_tab(self, tab: str, headers: list[str]) -> None:
        if not self.tab_exists(tab):
            self.service.spreadsheets().batchUpdate(
                spreadsheetId=self.sheet_id,
                body={"requests": [{"addSheet": {"properties": {"title": tab}}}]},
            ).execute()
            self.service.spreadsheets().values().update(
                spreadsheetId=self.sheet_id,
                range=f"'{tab}'!A1",
                valueInputOption="RAW",
                body={"values": [headers]},
            ).execute()
            return

        existing, _ = self.get_records(tab)
        if not existing:
            self.service.spreadsheets().values().update(
                spreadsheetId=self.sheet_id,
                range=f"'{tab}'!A1",
                valueInputOption="RAW",
                body={"values": [headers]},
            ).execute()
        elif existing != headers:
            raise SheetSchemaError(
                f"Tab '{tab}' có tiêu đề khác schema mong đợi. "
                f"Hiện có: {existing}. Cần: {headers}. Không ghi đè để tránh hỏng dữ liệu."
            )

    def append_rows(self, tab: str, rows: list[list]) -> None:
        if not rows:
            return
        self.service.spreadsheets().values().append(
            spreadsheetId=self.sheet_id,
            range=f"'{tab}'!A:A",
            valueInputOption="RAW",
            insertDataOption="INSERT_ROWS",
            body={"values": rows},
        ).execute()

    def update_cell(self, tab: str, row: int, header: str, value) -> None:
        headers, _ = self.get_records(tab)
        if header not in headers:
            raise SheetSchemaError(f"Tab '{tab}' không có cột '{header}'")
        letter = column_letter(headers.index(header) + 1)
        self.service.spreadsheets().values().update(
            spreadsheetId=self.sheet_id,
            range=f"'{tab}'!{letter}{row}",
            valueInputOption="RAW",
            body={"values": [[value]]},
        ).execute()
