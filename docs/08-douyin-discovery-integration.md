# Tích hợp khám phá nội dung Douyin

## Mục tiêu

Ứng dụng có thêm khu vực **Khám phá Douyin** trong tab **Nguồn** để người dùng:

- Lấy snapshot các từ khóa đang thịnh hành (hot search).
- Tìm video công khai theo từ khóa.
- Lọc kết quả tìm kiếm theo tổng hợp, nhiều lượt thích hoặc mới nhất; có thể giới hạn theo thời gian đăng.
- Chọn một video trong kết quả và chuyển nó sang luồng kiểm tra/tải video hiện có.
- Lưu dữ liệu kết quả theo JSONL để có thể xem lại độc lập với phiên mạng.

## Phân tích repo tham chiếu

Repo `C:\Users\Admin\Desktop\douyin-downloader` có giấy phép MIT. Phần phù hợp trực tiếp với yêu cầu nằm ở:

| Thành phần | Chức năng | Tích hợp vào Video Agent |
| --- | --- | --- |
| `core/discovery.py` | Lưu hot board và kết quả tìm kiếm thành JSONL | Lưu snapshot vào cache của từng project |
| `core/api_client.py` | Gọi hot-search và search endpoint, chuẩn hóa `aweme_info` | Adapter độc lập trong `video_agent/douyin_discovery.py` |
| `storage/metadata_handler.py` / downloader | Manifest và metadata media | Giữ downloader hiện có làm nơi tải một video đã chọn |
| Các downloader author/post/like/mix/music | Tải hàng loạt theo nguồn tài khoản | Để giai đoạn sau; cần giới hạn số lượng và quyền sử dụng rõ ràng |

`hot_board` của repo là bảng **từ khóa tìm kiếm đang nóng**, không phải bảng video chính thức. Vì vậy trong UI, chọn một dòng hot sẽ điền từ khóa và chạy tìm video; kết quả video có URL mới có nút tải.

## Phạm vi phiên bản này

1. Adapter không phụ thuộc lúc chạy vào repo tham chiếu.
2. Hỗ trợ hot search + tìm video; mỗi lần gọi tạo một snapshot JSONL dưới:

   ```text
   <cache>/projects/<project-id>/
   ├── download_manifest.jsonl
   ├── hot_board/YYYYMMDD_HHMMSS.jsonl
   └── search/<keyword>_YYYYMMDD_HHMMSS.jsonl
   ```

3. Cookie chỉ được đọc từ `cookies.txt` mà người dùng đã lưu trong ứng dụng; không được đưa vào project, manifest, log hoặc kết quả JSONL.
4. Kết quả chỉ là metadata công khai. Khi người dùng chọn tải, ứng dụng vẫn hiển thị xác nhận quyền sử dụng và dùng downloader hiện có.
5. Tác vụ chạy nền, có modal tiến trình và có thể yêu cầu hủy giống các tác vụ khác.

## Không làm trong phiên bản này

- Không tự động đăng nhập, vượt CAPTCHA, DRM, giới hạn nền tảng hoặc xác thực hai lớp.
- Không tự động tải hàng loạt tài khoản/like/collection/live.
- Không tuyên bố tránh Content ID hoặc sao chép nội dung không có quyền.

## Bước kế tiếp đề xuất

Sau khi hot search/tìm kiếm hoạt động ổn định, có thể bổ sung trang tài khoản công khai (video đã đăng) với giới hạn mặc định 20 mục, queue tải có xác nhận từng mục và manifest tương thích `download_manifest.jsonl`.
