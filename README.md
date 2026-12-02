# facebook-affiliate-automation

Hệ thống affiliate tự động, miễn phí, chạy trên GitHub Actions (không cần bật máy tính).
Chỉ dùng dữ liệu thật: không giả lập đơn, click, view, hoa hồng; link affiliate được giữ nguyên văn.

## Hiện trạng theo giai đoạn

| Giai đoạn | Nội dung | Trạng thái |
|---|---|---|
| 0 | Đọc Products, tạo bài DRAFT vào tab `Posts` (`generate_posts.py`, `affiliate.yml`) | Có sẵn, **giữ nguyên** |
| 1 | Chấm điểm sản phẩm, kịch bản tiếng Việt, caption, hashtag, CTA vào tab `Scripts` | **Xong** (có test) |
| 2 | Giọng đọc nữ tiếng Việt (TTS miễn phí) + dựng video 9:16 bằng FFmpeg | Chưa làm |
| 3 | Lịch đăng + đăng bài qua API chính thức | Chưa làm |
| 4 | Theo dõi click/đơn/hoa hồng từ báo cáo hợp lệ của Shopee/Lazada/mạng affiliate | Chưa làm |
| 5 | Phân tích hiệu quả, đề xuất sản phẩm, báo cáo hằng ngày, tự xử lý lỗi | Chưa làm |

## Giai đoạn 1: cách hoạt động

`python -m affiliate scripts` đọc tab **Products**, chỉ lấy dòng `approved = YES` và
`status` là `READY` hoặc `DRAFTED`, rồi:

1. Kiểm tra link affiliate (từ chối link mẫu/placeholder, không bao giờ sửa hay rút gọn link).
2. Chấm điểm 0-100 từ hoa hồng, đánh giá, lượt bán, mức giá, độ đầy đủ mô tả. Thiếu dữ liệu thì không đoán.
3. Tạo kịch bản chia cảnh (hook, giới thiệu, giá, CTA, câu công khai liên kết tiếp thị), caption và hashtag.
4. Gắn cờ `NEEDS_REVIEW` nếu mô tả có cụm dễ vi phạm quảng cáo (ví dụ "100%", "cam kết", "giảm cân").
5. Ghi vào tab **Scripts** (tự tạo nếu chưa có). Không sửa tab Products/Posts. Chạy lại không tạo trùng.

Cột tùy chọn trong Products (thêm nếu có dữ liệu thật): `description`, `price`, `commission_rate`,
`rating`, `sold_count`, `category`, `platform`.

Chạy thử cục bộ không cần Google: `python -m affiliate preview products.csv`.
Chạy test: `python -m unittest discover -s tests -t .`

## Workflow GitHub Actions

- `affiliate.yml` (cũ): tạo bài DRAFT, **không đổi**.
- `scripts.yml` (mới): chạy test, rồi tạo kịch bản lúc 08:30 giờ Việt Nam. Chạy tay có tùy chọn `dry_run` (mặc định bật).

Secrets cần có (đã dùng ở workflow cũ): `WIF_PROVIDER`, `GCP_SERVICE_ACCOUNT`, `GOOGLE_SHEET_ID`.
Không lưu mật khẩu hay khóa trong mã nguồn.

## Giới hạn nền tảng (sẽ xử lý ở các giai đoạn sau)

- **Facebook Reels**: đăng được qua Graph API cho Page, cần app và quyền duyệt.
- **YouTube Shorts**: đăng được qua YouTube Data API; dự án mới có thể bị giới hạn hạn mức hoặc để chế độ riêng tư tới khi xác minh.
- **TikTok**: Content Posting API cần app được duyệt; nếu chưa có thì dùng phương án xuất video + caption để đăng tay.
- **Shopee/Lazada**: không có API đăng bài. Số liệu click/đơn/hoa hồng chỉ lấy từ báo cáo hoặc API hợp lệ của chương trình affiliate bạn tham gia.
