# 04 — Chiến lược AI và tiết kiệm quota

## 1. Nguyên tắc quyết định

AI chỉ dùng khi tạo ra giá trị rõ hơn thuật toán/thư viện. “Token” chỉ áp dụng cho mô hình ngôn ngữ; STT/TTS thường tính theo phút hoặc ký tự. Giao diện phải quy đổi tất cả thành chi phí ước tính dễ hiểu.

## 2. Dùng gì ở đâu

| Tác vụ | Mặc định tiết kiệm | Khi nên dùng cloud AI | Không nên dùng LLM |
|---|---|---|---|
| Tải/probe/cắt/ghép/encode | downloader adapter + FFmpeg | Không cần | Toàn bộ media pipeline |
| Phát hiện im lặng/cảnh | VAD, histogram/audio signal | Khi local quá yếu | Gửi từng frame/video vào LLM |
| Phiên âm | model STT local đã tải | Máy yếu hoặc cần độ chính xác cao | Dùng chat model để “nghe” video dài |
| Dịch | translation memory + glossary + local model | Câu khó hoặc bản xuất cuối | Gửi lại toàn transcript mỗi lần sửa |
| Căn timestamp | thuật toán alignment | Trường hợp âm thanh phức tạp | Nhờ LLM tự đoán timestamp |
| TTS | engine local hoặc provider TTS | Cần giọng tự nhiên/licensed | Sinh lại cả video khi đổi một câu |
| Chọn highlight | điểm số từ cảnh, âm lượng, transcript | Xếp hạng vài ứng viên | Phân tích toàn video độ phân giải cao |
| Content đăng bài | template trước | LLM từ transcript tóm tắt | Gửi video hoặc lịch sử dự án thừa |
| Kiểm tra subtitle | quy tắc CPS/CPL/overlap | Review ngữ nghĩa đoạn nghi ngờ | Review lại mọi câu đã duyệt |

## 3. Bộ chọn chế độ

- **Offline**: mọi bước local; không phát sinh quota.
- **Tiết kiệm**: local STT, dịch theo batch chỉ câu mới, TTS local/cloud tùy chọn.
- **Cân bằng**: cloud cho STT hoặc dịch, cache toàn bộ kết quả.
- **Chất lượng cao**: cloud có kiểm tra chéo các cue độ tin cậy thấp; vẫn không gửi dữ liệu lặp.
- **Tùy chỉnh**: chọn provider theo từng bước.

## 4. Cơ chế giảm quota

1. Dùng phụ đề nhúng/có sẵn trước khi chạy STT.
2. VAD loại khoảng im lặng trước STT khi provider cho phép.
3. Hash theo audio segment/text/settings; cache STT, dịch và TTS.
4. Translation memory tái sử dụng câu giống hệt hoặc gần giống.
5. Batch nhiều cue trong một request có ID ngắn; prompt hệ thống cố định.
6. Chỉ gửi câu lân cận khi cần ngữ cảnh, không gửi toàn transcript.
7. Dùng glossary và output schema thay cho prompt giải thích dài.
8. Chỉ AI-review cue có confidence thấp, tên riêng mới hoặc vượt tốc độ đọc.
9. Tóm tắt phân cấp: cue → đoạn → toàn video; content dùng bản tóm tắt cache.
10. TTS cache theo `voice + text + speed + pitch`; sửa style sub không gọi TTS lại.
11. Dry-run hiển thị số phút STT/TTS, ký tự dịch và token LLM ước tính.
12. Đặt hard limit theo dự án/ngày và tự dừng trước khi vượt.
13. Với video local đã có subtitle, cho phép dịch trực tiếp subtitle và bỏ qua toàn bộ STT.
14. Với video local có nhiều audio track, chỉ xử lý track người dùng chọn thay vì trích xuất tất cả.

## 5. Chính sách chọn tự động

```text
Nếu có subtitle hợp lệ → dùng subtitle
Nếu không có:
  nếu máy đủ tài nguyên và người dùng ưu tiên chi phí → STT local
  nếu không → ước tính cloud và xin duyệt

Với mỗi cue dịch:
  exact translation-memory hit → tái sử dụng
  confidence cao + quy tắc đạt → chấp nhận nháp
  confidence thấp/tên riêng/mơ hồ → AI mạnh hơn hoặc người dùng duyệt
```

Người dùng luôn có thể khóa một bước ở `local`, `cloud` hoặc `manual`; chế độ Auto không được âm thầm đổi sang dịch vụ trả phí.

Trước khi chạy, `Cost Planner` hiển thị một bảng gồm bước nào chạy local/cloud, số phút/ký tự/token ước tính, cache hit, thời gian và mức chi phí tối đa. Nếu project import từ máy và chọn Offline, pipeline không được tạo bất kỳ kết nối mạng nào.

## 6. Dữ liệu và riêng tư

- Hiển thị chính xác dữ liệu nào rời khỏi máy trước khi bật provider.
- Cho phép loại bỏ tên file/metadata không cần thiết khỏi request.
- Không dùng dữ liệu để clone giọng; voice cloning không nằm trong MVP.
- Nút xóa cache cloud/local và retention cấu hình được.
