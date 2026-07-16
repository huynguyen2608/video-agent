# 05 — An toàn, bản quyền và tuân thủ

## 1. Ranh giới sản phẩm

Ứng dụng hỗ trợ tải và biến đổi video khi người dùng sở hữu nội dung, được cấp phép, nội dung public domain hoặc thuộc trường hợp sử dụng hợp pháp phù hợp. Khả năng tải kỹ thuật không đồng nghĩa với quyền tái đăng.

Không xây dựng hoặc quảng bá:

- “né bản quyền”, “qua Content ID” hoặc cam kết không bị gỡ video;
- thay đổi fingerprint, metadata, tốc độ, pitch, crop hay khung nhằm che giấu vi phạm;
- xóa watermark/attribution bắt buộc khi không có quyền;
- vượt DRM, paywall, kiểm soát truy cập hoặc cơ chế chống bot;
- clone giọng người thật khi chưa có sự đồng ý.

## 2. Tính năng thay thế hợp pháp

- Lưu bằng chứng quyền sử dụng/giấy phép và URL nguồn trong project.
- Kiểm tra track nhạc, logo, watermark và nhắc người dùng xác nhận quyền.
- Thay nhạc bằng thư viện đã cấp phép; tắt/duck track gốc.
- Thêm attribution hoặc credit vào video/content khi giấy phép yêu cầu.
- Xuất report liệt kê nguồn, asset, model/provider và các thay đổi đã thực hiện.
- Cảnh báo rằng dịch, lồng tiếng, crop hay đổi tốc độ không tự tạo ra quyền sở hữu mới.

## 3. Tải từ nền tảng

- Source adapter phải tuân thủ điều khoản hiện hành, giới hạn tốc độ và phương thức truy cập hợp lệ.
- Không lưu mật khẩu; nếu cần phiên đăng nhập, dùng cơ chế cookie/session do người dùng chủ động cung cấp và mã hóa cục bộ.
- Khi adapter bị chặn hoặc điều khoản không cho phép, chuyển sang hướng dẫn nhập tệp người dùng đã tải hợp lệ.

## 4. Checklist trước xuất

- [ ] Người dùng xác nhận quyền tải, chỉnh sửa và tái đăng.
- [ ] Nhạc, hình, font và giọng TTS có giấy phép phù hợp.
- [ ] Attribution/credit đã được thêm nếu cần.
- [ ] Không còn secret, cookie hoặc đường dẫn riêng tư trong metadata/log.
- [ ] Nội dung AI tạo đã được người dùng duyệt.
- [ ] Video không mạo danh cá nhân hoặc gây hiểu nhầm về giọng nói.

