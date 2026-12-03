# facebook-affiliate-automation

Hệ thống affiliate tự động, miễn phí, chạy trên GitHub Actions (không cần bật máy tính).
Chỉ dùng dữ liệu thật: không giả lập đơn, click, view, hoa hồng; link affiliate giữ nguyên văn.

```
Products (bạn duyệt) -> Scripts -> Videos -> Schedule -> đăng (YouTube/Facebook) hoặc gói đăng tay (TikTok)
                                                              -> Metrics (YouTube thật + CSV affiliate) -> Reports
```

## Hiện trạng

| Giai đoạn | Nội dung | Trạng thái |
|---|---|---|
| 0 | Tạo bài DRAFT vào tab `Posts` (`generate_posts.py`, `affiliate.yml`) | Có sẵn, **giữ nguyên** |
| 1 | Chấm điểm, kịch bản tiếng Việt, caption, hashtag, CTA -> tab `Scripts` | Xong, có test |
| 2 | Giọng nữ `vi-VN-HoaiMyNeural` (edge-tts, miễn phí) + video 9:16 bằng FFmpeg -> tab `Videos` | Xong. Video đã render thật; giọng thật chỉ chạy được khi có mạng tới dịch vụ TTS (trên GitHub Actions) |
| 3 | Lịch đăng (tab `Schedule`), đăng YouTube Shorts / Facebook Reels qua API chính thức, gói đăng tay cho TikTok | Xong, test bằng HTTP giả. **Chưa kiểm chứng với tài khoản thật** |
| 4 | Thu lượt xem YouTube thật, nhập CSV báo cáo click/đơn/hoa hồng -> tab `Metrics` | Xong, test |
| 5 | Phân tích, đề xuất sản phẩm tiếp theo, báo cáo hằng ngày (tab `Reports` + trang tóm tắt của job), tự mở issue khi lỗi | Xong, test |

## Cách dùng hằng ngày

1. Trong tab **Products**, thêm sản phẩm với link affiliate THẬT của bạn, đặt `approved = YES`, `status = READY`.
   Cột tùy chọn (chỉ điền số thật): `description, price, commission_rate, rating, sold_count, category, platform`.
   Ảnh nền: chỉ khi bạn có quyền dùng, điền `media_url` (https) và `media_rights = YES`; nếu không, video dùng nền trơn.
2. Workflow `daily.yml` tự chạy 08:30, 11:30, 19:30, 21:00 giờ VN: tạo kịch bản, dựng video, lập lịch, đăng bài đến giờ, thu số liệu, lập báo cáo.
3. Tab **Scripts**: dòng `NEEDS_REVIEW` (mô tả có cụm dễ vi phạm như "100%", "cam kết", "giảm cân") KHÔNG tự dựng video. Sửa mô tả rồi đổi trạng thái thành `APPROVED`.
4. Bài TikTok: tải artifact `affiliate-output` (thư mục `manual/tiktok/<mã>/` có video + caption) rồi đăng tay.
5. Click/đơn/hoa hồng: tải CSV từ trang quản lý chương trình affiliate, rồi chạy `python -m affiliate import-report file.csv --source shopee`
   (CSV cần cột mã sản phẩm `product_id`/`sub_id` và `date`; có thể có `clicks`, `orders`, `commission`).
6. Xem báo cáo: tab **Reports** hoặc trang tóm tắt của lần chạy trong GitHub Actions.

Chạy thử an toàn: Actions -> Affiliate Daily Pipeline -> Run workflow (mặc định `dry_run` bật, không ghi/đăng gì).
Chạy cục bộ không cần Google: `python -m affiliate preview products.csv`. Test: `python -m unittest discover -s tests -t .`

## Cấu hình GitHub

Secrets đã dùng ở workflow cũ: `WIF_PROVIDER`, `GCP_SERVICE_ACCOUNT`, `GOOGLE_SHEET_ID`.

Secrets mới (chỉ thêm nền tảng nào bạn muốn đăng tự động; thiếu thì nền tảng đó chuyển sang gói đăng tay):

| Nền tảng | Secrets | Ghi chú |
|---|---|---|
| YouTube Shorts | `YT_CLIENT_ID`, `YT_CLIENT_SECRET`, `YT_REFRESH_TOKEN` | OAuth scope `youtube.upload`. Dự án API chưa được kiểm duyệt có thể bị khóa video ở chế độ riêng tư; đặt biến `YT_PRIVACY=private` để thử |
| Số liệu YouTube | `YT_API_KEY` (khuyên dùng) | Chỉ cần quyền đọc; nếu không có thì dùng OAuth ở trên |
| Facebook Reels | `FB_PAGE_ID`, `FB_PAGE_TOKEN` | Page access token dài hạn, quyền đăng video cho Page; app có thể cần duyệt |

Variables (tùy chọn): `PLATFORMS` (mặc định `youtube,facebook,tiktok`), `SLOT_TIMES` (mặc định `11:30,19:30,21:00`), `YT_PRIVACY`.
Không có mật khẩu hay khóa nào nằm trong mã nguồn.

## Giới hạn nền tảng

- **TikTok**: Content Posting API cần ứng dụng được TikTok duyệt, nên hệ thống xuất gói đăng tay thay vì đăng tự động.
- **Shopee / Lazada**: không có API đăng bài và không có API công khai lấy click/đơn cho tài khoản cá nhân. Số liệu chỉ lấy từ CSV báo cáo hợp lệ do bạn tải về.
- **Facebook**: số liệu xem Reels chưa được thu tự động (chưa có luồng đã kiểm chứng); nhập qua CSV nếu cần.
- **Tìm sản phẩm**: hệ thống chấm điểm và đề xuất từ sản phẩm bạn đã thêm. Không cào dữ liệu Shopee/Lazada (vi phạm điều khoản); bạn tự thêm sản phẩm từ trang affiliate.
- **Đăng trùng**: dòng kẹt `PUBLISHING` nghĩa là tiến trình dừng giữa chừng. Kiểm tra tay đã đăng chưa rồi mới đặt lại `PLANNED`.
