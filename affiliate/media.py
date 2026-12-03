"""Ảnh nền cho video: chỉ dùng ảnh người dùng có quyền sử dụng.

Quy tắc bản quyền:
- Chỉ tải ảnh khi tab Products có `media_url` VÀ `media_rights = YES` (người dùng xác nhận
  mình có quyền dùng, ví dụ ảnh của chính họ hoặc ảnh được chương trình affiliate cho phép).
- Không có cả hai thì video dùng nền trơn có tên sản phẩm. Không tìm hay tải ảnh/video từ nơi khác.
"""

from __future__ import annotations

import urllib.request
from pathlib import Path
from urllib.parse import urlparse

MAX_BYTES = 8 * 1024 * 1024
ALLOWED_TYPES = {"image/jpeg": ".jpg", "image/png": ".png", "image/webp": ".webp"}


def has_rights(record: dict) -> bool:
    return (
        str(record.get("media_rights", "")).strip().upper() == "YES"
        and bool(str(record.get("media_url", "")).strip())
    )


def fetch_media(record: dict, dest_dir: Path) -> Path | None:
    """Trả về đường dẫn ảnh đã tải, hoặc None (dùng nền trơn)."""
    if not has_rights(record):
        return None

    url = str(record["media_url"]).strip()
    if urlparse(url).scheme != "https":
        return None

    request = urllib.request.Request(url, headers={"User-Agent": "affiliate-automation/0.3"})
    try:
        with urllib.request.urlopen(request, timeout=20) as response:  # noqa: S310
            content_type = response.headers.get_content_type()
            extension = ALLOWED_TYPES.get(content_type)
            if not extension:
                return None
            data = response.read(MAX_BYTES + 1)
    except Exception:  # noqa: BLE001 - mọi lỗi mạng đều quay về nền trơn
        return None

    if len(data) > MAX_BYTES or not data:
        return None

    dest_dir.mkdir(parents=True, exist_ok=True)
    path = dest_dir / f"media{extension}"
    path.write_bytes(data)
    return path
