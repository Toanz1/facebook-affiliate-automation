"""Mô hình sản phẩm và các hàm đọc số liệu từ Google Sheets.

Link affiliate được giữ NGUYÊN VĂN (chỉ cắt khoảng trắng hai đầu). Code ở đây
không bao giờ viết lại, rút gọn, thêm hoặc bớt tham số tracking.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from urllib.parse import urlparse

PLACEHOLDER_HOSTS = {
    "example.com",
    "example.org",
    "example.net",
    "localhost",
    "127.0.0.1",
}
PLACEHOLDER_TOKENS = ("your_", "replace_me", "replaceme", "xxxx", "placeholder", "<", ">")

# Chỉ dùng để CẢNH BÁO (không chặn): link ngoài danh sách này cần người xem lại.
KNOWN_HOST_SUFFIXES = (
    "shopee.vn",
    "shope.ee",
    "lazada.vn",
    "accesstrade.vn",
    "isclix.com",
    "invl.me",
    "involve.asia",
    "tiktok.com",
)

_THOUSANDS = re.compile(r"^\d{1,3}([.,]\d{3})+$")
_MONEY = re.compile(r"([\d.,]+)(nghìn|ngàn|triệu|tr|k)?")
_UNITS = {"k": 1e3, "nghìn": 1e3, "ngàn": 1e3, "tr": 1e6, "triệu": 1e6}


def parse_money(value) -> float | None:
    """'199.000đ', '1,299,000', '199k', '1,2tr' -> số (VND). Không đọc được -> None."""
    if value is None:
        return None
    text = str(value).strip().lower()
    text = re.sub(r"vnđ|vnd|₫|đ|\s", "", text).rstrip("+")
    if not text:
        return None
    match = _MONEY.fullmatch(text)
    if not match:
        return None
    number, unit = match.groups()
    if _THOUSANDS.match(number):
        number = re.sub(r"[.,]", "", number)
    else:
        number = number.replace(",", ".")
        if number.count(".") > 1:
            return None
    try:
        return float(number) * _UNITS.get(unit, 1)
    except ValueError:
        return None


def parse_float(value) -> float | None:
    if value is None:
        return None
    text = str(value).strip().replace(",", ".")
    if not text:
        return None
    try:
        return float(text)
    except ValueError:
        return None


def parse_percent(value) -> float | None:
    """'8%' -> 8.0 ; '8' -> 8.0 ; '0.08' (không có %) -> 8.0."""
    if value is None:
        return None
    text = str(value).strip()
    has_percent = "%" in text
    number = parse_float(text.replace("%", ""))
    if number is None:
        return None
    if not has_percent and 0 < number <= 1:
        number *= 100
    return number


@dataclass
class Product:
    product_id: str
    name: str
    affiliate_url: str
    description: str = ""
    price: float | None = None
    platform: str = ""
    category: str = ""
    commission_rate: float | None = None
    rating: float | None = None
    sold_count: int | None = None
    row: int = 0
    problems: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)

    @property
    def valid(self) -> bool:
        return not self.problems

    @classmethod
    def from_record(cls, record: dict) -> "Product":
        get = lambda key: str(record.get(key, "") or "").strip()  # noqa: E731

        product = cls(
            product_id=get("product_id"),
            name=get("product_name"),
            affiliate_url=get("affiliate_url"),
            description=get("description"),
            price=parse_money(record.get("price")),
            platform=get("platform").lower(),
            category=get("category"),
            commission_rate=parse_percent(record.get("commission_rate")),
            rating=parse_float(record.get("rating")),
            sold_count=None,
            row=int(record.get("_row", 0) or 0),
        )

        sold = parse_money(record.get("sold_count"))
        product.sold_count = int(sold) if sold is not None else None

        product._validate()
        return product

    def _validate(self) -> None:
        if not self.product_id:
            self.problems.append("thiếu product_id")
        if not self.name:
            self.problems.append("thiếu product_name")
        self._validate_url()

        if self.rating is not None and not 0 <= self.rating <= 5:
            self.warnings.append(f"rating ngoài khoảng 0-5 ({self.rating}), bỏ qua")
            self.rating = None
        if self.commission_rate is not None and not 0 <= self.commission_rate <= 100:
            self.warnings.append(
                f"commission_rate ngoài khoảng 0-100 ({self.commission_rate}), bỏ qua"
            )
            self.commission_rate = None

    def _validate_url(self) -> None:
        url = self.affiliate_url
        if not url:
            self.problems.append("thiếu affiliate_url")
            return
        parsed = urlparse(url)
        if parsed.scheme not in ("http", "https") or not parsed.netloc:
            self.problems.append("affiliate_url không phải http(s) hợp lệ")
            return
        host = (parsed.hostname or "").lower()
        lowered = url.lower()
        if (
            host in PLACEHOLDER_HOSTS
            or host.endswith((".invalid", ".test", ".example"))
            or any(token in lowered for token in PLACEHOLDER_TOKENS)
        ):
            self.problems.append("affiliate_url là link mẫu/placeholder, không dùng được")
            return

        if not self.platform:
            if "shopee" in host or host.endswith("shope.ee"):
                self.platform = "shopee"
            elif "lazada" in host:
                self.platform = "lazada"

        if not host.endswith(KNOWN_HOST_SUFFIXES):
            self.warnings.append(f"domain lạ ({host}), hãy kiểm tra đúng link affiliate")
