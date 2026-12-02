"""Tạo kịch bản video, caption, hashtag, CTA tiếng Việt bằng template (miễn phí, không cần LLM).

Quy tắc nội dung:
- Chỉ dùng thông tin có trong Google Sheets (tên, mô tả, giá). Không bịa thông số,
  lượt bán, khuyến mãi hay lời chứng thực "mình đã dùng".
- Luôn có câu công khai liên kết tiếp thị liên kết.
- Link affiliate được chèn nguyên văn vào caption.
- Mô tả có cụm từ dễ vi phạm chính sách quảng cáo thì gắn cờ để người duyệt.
"""

from __future__ import annotations

import random
import re
import unicodedata
from dataclasses import dataclass, field

from .config import SPEECH_SYLLABLES_PER_SECOND
from .models import Product

DISCLOSURE_TEXT = "Bài viết có chứa liên kết tiếp thị liên kết."
DISCLOSURE_SPOKEN = "Đây là liên kết tiếp thị liên kết."

HOOKS = [
    "Bạn đang tìm {short}? Xem nhanh thông tin bên dưới nhé.",
    "Đang cân nhắc {short}? Cùng điểm qua nhanh thông tin sản phẩm.",
    "Giới thiệu nhanh {short} dành cho bạn nào đang quan tâm.",
    "{short}: thông tin cần biết trước khi quyết định mua.",
]

BRIDGES = [
    "Trước khi mua, hãy xem sản phẩm có phù hợp với nhu cầu của bạn không.",
    "Mỗi người có nhu cầu khác nhau, nên hãy đọc kỹ thông tin trước khi chọn.",
]

CTAS = [
    "Link sản phẩm nằm ở phần mô tả, bạn bấm vào để xem giá mới nhất.",
    "Bạn bấm vào link ở phần mô tả để xem chi tiết và giá hiện tại.",
]

RISKY_PATTERNS = [
    r"100\s*%",
    r"số\s*1",
    r"tốt\s*nhất",
    r"duy\s*nhất",
    r"cam\s*kết",
    r"chữa",
    r"điều\s*trị",
    r"khỏi\s*(hẳn|bệnh)",
    r"giảm\s*cân",
    r"vĩnh\s*viễn",
    r"hiệu\s*quả\s*ngay",
    r"không\s*tác\s*dụng\s*phụ",
    r"trắng\s*da",
]
_RISKY = [re.compile(p, re.IGNORECASE) for p in RISKY_PATTERNS]

_EMOJI = re.compile("[\U00010000-\U0010ffff☀-➿️‍]")
_BRACKETS = re.compile(r"\[[^\]]*\]|\([^)]*\)|【[^】]*】")
_URL = re.compile(r"https?://\S+")
_NOISE_WORDS = re.compile(r"\b(freeship|free ship|hot|sale|sỉ|hàng mới về)\b", re.IGNORECASE)


@dataclass
class Scene:
    kind: str
    text: str
    seconds: float


@dataclass
class ContentPack:
    hook: str
    scenes: list[Scene]
    script_vi: str
    caption: str
    hashtags: list[str]
    cta: str
    disclosure: str
    est_seconds: float
    flags: list[str] = field(default_factory=list)


def clean_text(text: str) -> str:
    text = _URL.sub("", text or "")
    text = _EMOJI.sub("", text)
    text = re.sub(r"\s+", " ", text)
    return text.strip(" -–—|,;:")


def short_name(name: str, max_words: int = 10) -> str:
    cleaned = _BRACKETS.sub(" ", clean_text(name))
    cleaned = _NOISE_WORDS.sub(" ", cleaned)
    cleaned = re.sub(r"\s+", " ", cleaned).strip(" -–—|,;:")
    words = cleaned.split()
    return " ".join(words[:max_words]) or clean_text(name)


def trim_words(text: str, max_words: int) -> str:
    words = clean_text(text).split()
    if len(words) <= max_words:
        return " ".join(words)
    trimmed = " ".join(words[:max_words]).rstrip(" ,;:-")
    return trimmed + "..."


def format_vnd(price: float) -> str:
    return f"{int(round(price)):,}".replace(",", ".") + "đ"


def spoken_vnd(price: float) -> str:
    total = int(round(price / 1000.0)) * 1000
    millions, rest = divmod(total, 1_000_000)
    thousands = rest // 1000
    parts = []
    if millions:
        parts.append(f"{millions} triệu")
    if thousands:
        parts.append(f"{thousands} nghìn")
    if not parts:
        return f"{int(round(price))} đồng"
    return " ".join(parts) + " đồng"


def estimate_seconds(text: str) -> float:
    syllables = len(text.split())
    return round(max(1.5, syllables / SPEECH_SYLLABLES_PER_SECOND), 1)


def fold_hashtag(text: str) -> str:
    text = text.replace("đ", "d").replace("Đ", "D")
    text = unicodedata.normalize("NFD", text)
    text = "".join(ch for ch in text if not unicodedata.combining(ch))
    return re.sub(r"[^a-zA-Z0-9]", "", text).lower()


def build_hashtags(product: Product, limit: int = 6) -> list[str]:
    tags = ["#reviewsanpham", "#muasamonline", "#goiymuasam"]
    if product.category:
        folded = fold_hashtag(product.category)
        if folded:
            tags.insert(0, f"#{folded}")
    if product.platform in ("shopee", "lazada"):
        tags.append(f"#{product.platform}")
    seen, unique = set(), []
    for tag in tags:
        if tag not in seen:
            seen.add(tag)
            unique.append(tag)
    return unique[:limit]


def detect_risky_claims(*texts: str) -> list[str]:
    haystack = " ".join(texts).lower()
    flags = []
    for pattern in _RISKY:
        match = pattern.search(haystack)
        if match:
            flags.append(f"RISKY_CLAIM:{match.group(0).strip()}")
    return flags


def build_content(product: Product) -> ContentPack:
    """Kết quả luôn giống nhau cho cùng một product_id (chạy lại không đổi nội dung)."""
    rng = random.Random(product.product_id)

    short = short_name(product.name)
    description = trim_words(product.description, 25)

    hook = rng.choice(HOOKS).format(short=short)
    bridge = rng.choice(BRIDGES)
    cta = rng.choice(CTAS)

    product_line = f"Sản phẩm này là {short}."
    if description:
        product_line += f" {description}."
        product_line = product_line.replace("..", ".")

    texts = [
        ("hook", hook),
        ("bridge", bridge),
        ("product", product_line),
    ]
    if product.price and product.price > 0:
        texts.append(
            (
                "price",
                f"Giá tham khảo khoảng {spoken_vnd(product.price)}, "
                "có thể thay đổi theo từng thời điểm.",
            )
        )
    texts.append(("cta", cta))
    texts.append(("disclosure", DISCLOSURE_SPOKEN))

    scenes = [Scene(kind, text, estimate_seconds(text)) for kind, text in texts]
    script_vi = " ".join(scene.text for scene in scenes)

    hashtags = build_hashtags(product)

    caption_lines = [short.upper(), ""]
    if description:
        caption_lines.append(f"✅ {description}")
    if product.price and product.price > 0:
        caption_lines.append(
            f"💰 Giá tham khảo: {format_vnd(product.price)} (có thể thay đổi)"
        )
    caption_lines += [
        f"🔎 Xem chi tiết: {product.affiliate_url}",
        "",
        f"📌 {DISCLOSURE_TEXT}",
        " ".join(hashtags),
    ]

    flags = detect_risky_claims(product.name, product.description)
    flags += [f"WARNING:{w}" for w in product.warnings]

    return ContentPack(
        hook=hook,
        scenes=scenes,
        script_vi=script_vi,
        caption="\n".join(caption_lines),
        hashtags=hashtags,
        cta=cta,
        disclosure=DISCLOSURE_TEXT,
        est_seconds=round(sum(scene.seconds for scene in scenes), 1),
        flags=flags,
    )
