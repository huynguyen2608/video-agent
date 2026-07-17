# Triển khai production không dùng FunASR

## Phạm vi engine local

- Phiên âm mặc định duy nhất là `faster-whisper small` với CPU `int8`.
- Máy yếu dùng đoạn audio tối đa 10 phút; các profile khác tối đa 15 phút.
- Lồng tiếng dùng Piper tiếng Việt nếu có model và Windows Speech cho các giọng đã cài.
- FunASR không nằm trong giao diện, dependency hay luồng xử lý của sản phẩm.

## Các hạng mục triển khai tiếp theo

1. **Độ tin cậy pipeline:** mỗi job có trạng thái, tiến trình, hủy và lưu lại project.
2. **Hàng đợi:** thêm nhiều URL/tệp, chạy tuần tự, có thể bỏ qua hoặc chạy lại mục lỗi.
3. **Engine local:** xem trạng thái dependency/model/giọng, không tự tải model khi chưa có hành động rõ ràng từ người dùng.
4. **Nguồn:** giữ luồng Douyin discovery hiện có; bổ sung tra cứu Bilibili qua adapter downloader và cho phép chọn chất lượng tối đa trước khi tải.
5. **Xuất bản:** Quality Gate kiểm tra cue, âm thanh, tỷ lệ và quyền; content package tạo nội dung theo nền tảng cùng nhật ký quyền.
6. **Phân phối:** tạo bản Windows bằng PyInstaller sau khi kiểm tra được pipeline trên máy đã có dependencies.

## Nguyên tắc an toàn

- Chỉ tải nội dung công khai mà người dùng có quyền sử dụng.
- Không có tính năng vượt DRM, né Content ID hay làm sai lệch metadata để tránh bản quyền.
- Cookie chỉ được dùng cục bộ cho phiên tải do người dùng khởi tạo.
