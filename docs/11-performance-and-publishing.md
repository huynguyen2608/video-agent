# Hiệu năng, kiểm tra chất lượng và xuất bản

## Profile xử lý

| Profile | Mục tiêu | Chia audio STT | Khuyến nghị |
| --- | --- | --- | --- |
| Máy yếu | Giảm nguy cơ thiếu RAM | 10 phút | Mặc định cho máy 8 GB RAM, chạy một tác vụ AI |
| Cân bằng | Thời gian và độ ổn định | 15 phút | Máy có RAM trống tốt |
| Chất lượng | Ưu tiên độ dài đoạn xử lý | 15 phút | Chỉ dùng khi không chạy ứng dụng nặng khác |

Profile không tự đổi model hay gọi cloud. `faster-whisper small · CPU int8` là engine phiên âm mặc định duy nhất.

## Preset xuất

- **TikTok / Reels**: video ngắn 9:16, 90 giây.
- **YouTube**: video ngắn 16:9, 180 giây.
- **Facebook vuông**: video ngắn 1:1, 90 giây.

Người dùng vẫn có thể điều chỉnh lại độ dài và tỷ lệ sau khi áp preset.

## Quality Gate

Trước khi render, ứng dụng kiểm tra tệp nguồn, thời lượng, audio, timeline subtitle, quyền sử dụng và ước tính dung lượng H.264/AAC. Cảnh báo không tự chặn xuất, trừ khi tệp nguồn không đọc được.

## Phục hồi tác vụ

Project lưu lịch sử task. Nếu mở lại project sau khi ứng dụng đóng trong lúc xử lý, task còn trạng thái `running` được chuyển thành `paused` để tránh hiển thị sai là đã hoàn tất; người dùng chạy lại bước đó khi sẵn sàng.
