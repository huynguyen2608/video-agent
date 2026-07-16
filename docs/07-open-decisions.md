# 07 — Các quyết định cần chốt

Không cần trả lời tất cả ngay. Các quyết định nhóm A ảnh hưởng trực tiếp đến kiến trúc và nên chốt trước khi bắt đầu code.

## A. Bắt buộc trước khi code

1. **Hệ điều hành**: chỉ Windows 10/11 hay cần macOS ngay từ đầu?
2. **Phần cứng tối thiểu**: RAM, dung lượng trống, GPU NVIDIA/AMD/Intel hay phải chạy tốt CPU-only?
3. **Offline/cloud**: mặc định offline hoàn toàn, hay cho phép cloud STT/dịch/TTS khi người dùng nhập API key?
4. **Nguồn hợp pháp**: chỉ nội dung tài khoản/người dùng sở hữu và tệp local, hay cần workflow ghi nhận giấy phép từ bên thứ ba?
5. **Ngôn ngữ nguồn**: ưu tiên tiếng Trung phổ thông; có cần Quảng Đông, tiếng địa phương hoặc nhiều speaker không?
6. **MVP downloader**: URL công khai không đăng nhập trước, hay bắt buộc hỗ trợ cookie/session ngay? Import local luôn được triển khai trước và không phụ thuộc quyết định này.

## B. Chốt trong giai đoạn prototype

7. Mức chỉnh sửa: workflow preset đơn giản hay timeline gần giống editor chuyên nghiệp?
8. Phụ đề cũ: chỉ blur/crop/mask hay cần inpaint theo chuyển động?
9. TTS: chấp nhận giọng local chất lượng vừa để tiết kiệm, hay ưu tiên cloud tự nhiên?
10. Video ngắn: người dùng chọn đoạn hay AI tự đề xuất rồi người dùng duyệt?
11. Content đăng bài: cần bao nhiêu biến thể/giọng văn và có glossary thương hiệu không?
12. Định dạng đầu ra bắt buộc: MP4 H.264/AAC là đủ hay cần H.265/AV1/MKV?

## C. Số liệu cần đo bằng video mẫu

- Thời gian proxy, STT và render cho video 10/30/120 phút.
- RAM/VRAM/ổ đĩa khi tách stem và tạo cache.
- Độ lệch timestamp sau khi ghép segment.
- Chi phí cloud theo một giờ video ở từng chế độ.
- Tỷ lệ cue cần người dùng sửa và chất lượng TTS theo giọng.

## Đề xuất mặc định để bắt đầu

- Windows 10/11, CPU-only chạy được; NVIDIA tăng tốc nếu có.
- Tauri + React/TypeScript, Python worker, FFmpeg và SQLite.
- Local-first; cloud là tùy chọn BYOK với hard budget.
- Tiếng Trung → Việt/Anh; URL công khai + tệp local trong MVP.
- Video H.264/AAC; phụ đề SRT/ASS; project không phá hủy.
- Highlight do hệ thống gợi ý, người dùng bắt buộc duyệt.
- Màn hình nguồn có `Tải từ URL` và `Import video từ máy`; local import mặc định liên kết, không sao chép.
- Import local là vertical slice đầu tiên để phát triển và kiểm thử toàn pipeline trước khi nối downloader.
