"""Hằng số và schema dùng chung.

Nguyên tắc: chỉ THÊM tab/cột mới, không đổi cấu trúc tab Products và Posts
đang được generate_posts.py sử dụng.
"""

from __future__ import annotations

VN_UTC_OFFSET_HOURS = 7

PRODUCTS_TAB = "Products"
SCRIPTS_TAB = "Scripts"

SCRIPTS_HEADERS = [
    "product_id",
    "product_name",
    "affiliate_url",
    "platform",
    "score",
    "hook",
    "script_vi",
    "scenes_json",
    "caption",
    "hashtags",
    "cta",
    "disclosure",
    "est_seconds",
    "flags",
    "status",
    "created_at",
]

STATUS_SCRIPT_DRAFT = "SCRIPT_DRAFT"
STATUS_NEEDS_REVIEW = "NEEDS_REVIEW"

# generate_posts.py đổi READY -> DRAFTED, nên cả hai trạng thái đều được
# phép tạo kịch bản. Chống trùng bằng tab Scripts, không sửa tab Products.
ELIGIBLE_PRODUCT_STATUSES = {"READY", "DRAFTED"}

DEFAULT_DAILY_LIMIT = 5

# Tốc độ đọc tiếng Việt ước lượng (âm tiết/giây) để tính độ dài cảnh.
SPEECH_SYLLABLES_PER_SECOND = 3.2

# --- Giai đoạn 2: video ---
VIDEOS_TAB = "Videos"
VIDEOS_HEADERS = [
    "product_id",
    "video_file",
    "duration",
    "voice",
    "real_voice",
    "background",
    "status",
    "created_at",
]
STATUS_APPROVED = "APPROVED"  # người dùng tự đặt trong tab Scripts
STATUS_VIDEO_READY = "VIDEO_READY"
STATUS_VIDEO_FAILED = "VIDEO_FAILED"
DEFAULT_VIDEO_LIMIT = 3
OUTPUT_DIR = "output"

# --- Giai đoạn 3: lịch đăng và đăng bài ---
SCHEDULE_TAB = "Schedule"
SCHEDULE_HEADERS = [
    "product_id",
    "platform",
    "scheduled_at",
    "status",
    "attempts",
    "post_id",
    "post_url",
    "error",
    "updated_at",
]
STATUS_PLANNED = "PLANNED"
STATUS_PUBLISHING = "PUBLISHING"  # đã nhận việc; nếu treo ở đây, kiểm tra tay để tránh đăng trùng
STATUS_PUBLISHED = "PUBLISHED"
STATUS_FAILED = "FAILED"
STATUS_MANUAL = "MANUAL_REQUIRED"
MAX_PUBLISH_ATTEMPTS = 3
DEFAULT_PLATFORMS = ["youtube", "facebook", "tiktok"]
DEFAULT_SLOT_TIMES = ["11:30", "19:30", "21:00"]
MANUAL_DIR = "manual"

# --- Giai đoạn 4-5: theo dõi, phân tích, báo cáo ---
METRICS_TAB = "Metrics"
METRICS_HEADERS = [
    "date",
    "product_id",
    "platform",
    "views",
    "likes",
    "clicks",
    "orders",
    "commission_vnd",
    "source",
    "collected_at",
]
REPORTS_TAB = "Reports"
REPORTS_HEADERS = ["date", "report_markdown"]
