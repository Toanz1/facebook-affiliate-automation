"""Phân tích hiệu quả và đề xuất sản phẩm tiếp theo, chỉ từ số liệu thật có trong Sheets.

Quy tắc: thiếu dữ liệu thì ghi "chưa có dữ liệu", không ước lượng, không bịa chỉ số.
Điểm đề xuất = điểm sản phẩm (scoring.py) + thưởng tối đa 10 điểm cho danh mục đã có đơn thật.
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field
from datetime import datetime

from .config import ELIGIBLE_PRODUCT_STATUSES, STATUS_FAILED, STATUS_MANUAL, STATUS_PUBLISHING
from .models import Product, parse_money
from .scoring import score_product

CATEGORY_BONUS_MAX = 10


def _num(value) -> float:
    number = parse_money(value)
    return number if number is not None else 0.0


def _has(value) -> bool:
    return value is not None and str(value).strip() != ""


@dataclass
class ProductStats:
    product_id: str
    name: str = ""
    category: str = ""
    views: int = 0
    likes: int = 0
    clicks: int = 0
    orders: int = 0
    commission: float = 0.0
    has_views: bool = False
    has_clicks: bool = False
    has_orders: bool = False

    @property
    def ctr(self) -> float | None:
        return self.clicks / self.views * 100 if self.has_views and self.has_clicks and self.views else None

    @property
    def conversion(self) -> float | None:
        return self.orders / self.clicks * 100 if self.has_clicks and self.has_orders and self.clicks else None


@dataclass
class Report:
    date: str
    stats: list[ProductStats]
    recommendations: list[tuple[Product, int, str]] = field(default_factory=list)
    problems: list[str] = field(default_factory=list)
    totals: dict = field(default_factory=dict)
    markdown: str = ""


def aggregate(metrics: list[dict], products: list[dict]) -> list[ProductStats]:
    info = {str(p.get("product_id", "")).strip(): p for p in products}
    stats: dict[str, ProductStats] = {}
    latest_views: dict[tuple[str, str], tuple[str, int, int]] = {}

    for row in metrics:
        pid = str(row.get("product_id", "")).strip()
        if not pid:
            continue
        item = stats.setdefault(
            pid,
            ProductStats(pid, str(info.get(pid, {}).get("product_name", "")), str(info.get(pid, {}).get("category", ""))),
        )
        if _has(row.get("views")):
            key = (pid, str(row.get("platform", "")))
            stamp = str(row.get("collected_at", ""))
            if key not in latest_views or stamp >= latest_views[key][0]:
                latest_views[key] = (stamp, int(_num(row["views"])), int(_num(row.get("likes"))))
        if _has(row.get("clicks")):
            item.clicks += int(_num(row["clicks"]))
            item.has_clicks = True
        if _has(row.get("orders")):
            item.orders += int(_num(row["orders"]))
            item.has_orders = True
        if _has(row.get("commission_vnd")):
            item.commission += _num(row["commission_vnd"])

    for (pid, _platform), (_stamp, views, likes) in latest_views.items():
        stats[pid].views += views
        stats[pid].likes += likes
        stats[pid].has_views = True
    return sorted(stats.values(), key=lambda s: (s.commission, s.orders, s.views), reverse=True)


def recommend(products: list[dict], scripted_ids: set[str], stats: list[ProductStats], limit: int = 5):
    category_orders: dict[str, int] = defaultdict(int)
    for item in stats:
        if item.category and item.orders > 0:
            category_orders[item.category] += item.orders
    top_orders = max(category_orders.values(), default=0)

    ranked = []
    for record in products:
        status = str(record.get("status", "")).strip().upper()
        if status not in ELIGIBLE_PRODUCT_STATUSES or str(record.get("approved", "")).strip().upper() != "YES":
            continue
        product = Product.from_record(record)
        if not product.valid or product.product_id in scripted_ids:
            continue
        base = score_product(product).score
        bonus, reason = 0, f"điểm sản phẩm {base}"
        if top_orders and product.category in category_orders:
            bonus = round(CATEGORY_BONUS_MAX * category_orders[product.category] / top_orders)
            reason += f", danh mục '{product.category}' đã có {category_orders[product.category]} đơn thật (+{bonus})"
        ranked.append((product, base + bonus, reason))
    ranked.sort(key=lambda r: r[1], reverse=True)
    return ranked[:limit]


def find_problems(schedule: list[dict]) -> list[str]:
    problems = []
    for row in schedule:
        status = str(row.get("status", "")).strip()
        label = f"{row.get('platform')}/{row.get('product_id')}"
        if status == STATUS_FAILED:
            problems.append(f"Đăng lỗi {label} (lần {row.get('attempts')}): {row.get('error')}")
        elif status == STATUS_PUBLISHING:
            problems.append(f"Kẹt PUBLISHING {label}: kiểm tra tay xem đã đăng chưa trước khi đặt lại PLANNED")
        elif status == STATUS_MANUAL:
            problems.append(f"Cần đăng tay {label}: {row.get('error')}")
    return problems


def _fmt_pct(value: float | None) -> str:
    return "chưa có dữ liệu" if value is None else f"{value:.1f}%"


def build_report(
    metrics: list[dict], products: list[dict], scripts: list[dict], schedule: list[dict], now: datetime
) -> Report:
    stats = aggregate(metrics, products)
    scripted = {str(r.get("product_id", "")).strip() for r in scripts}
    report = Report(date=now.date().isoformat(), stats=stats)
    report.recommendations = recommend(products, scripted, stats)
    report.problems = find_problems(schedule)
    report.totals = {
        "views": sum(s.views for s in stats),
        "clicks": sum(s.clicks for s in stats),
        "orders": sum(s.orders for s in stats),
        "commission": sum(s.commission for s in stats),
        "published": sum(1 for r in schedule if str(r.get("status", "")).strip() == "PUBLISHED"),
    }

    t = report.totals
    lines = [f"# Báo cáo affiliate {report.date}", ""]
    lines.append(
        f"Đã đăng: **{t['published']}** bài | Lượt xem: **{t['views']:,}** | "
        f"Click: **{t['clicks']:,}** | Đơn: **{t['orders']:,}** | Hoa hồng: **{t['commission']:,.0f}đ**"
    )
    if not stats:
        lines += ["", "_Chưa có số liệu nào trong tab Metrics. Hãy nhập báo cáo từ trang affiliate bằng `import-report`._"]
    else:
        lines += ["", "## Sản phẩm theo hoa hồng", "", "| Sản phẩm | Xem | Click | Đơn | Hoa hồng | CTR | Chốt đơn |", "|---|---:|---:|---:|---:|---:|---:|"]
        for s in stats[:10]:
            lines.append(
                f"| {s.name or s.product_id} | {s.views:,} | {s.clicks if s.has_clicks else '-'} | "
                f"{s.orders if s.has_orders else '-'} | {s.commission:,.0f}đ | {_fmt_pct(s.ctr)} | {_fmt_pct(s.conversion)} |"
            )
    lines += ["", "## Đề xuất sản phẩm tiếp theo", ""]
    if report.recommendations:
        for product, score, reason in report.recommendations:
            lines.append(f"- **{product.name}** ({product.product_id}): {score} điểm, {reason}")
    else:
        lines.append("_Không còn sản phẩm đã duyệt chưa làm kịch bản. Hãy thêm và duyệt sản phẩm mới trong tab Products._")
    if report.problems:
        lines += ["", "## Cần xử lý", ""] + [f"- {p}" for p in report.problems]
    report.markdown = "\n".join(lines) + "\n"
    return report
