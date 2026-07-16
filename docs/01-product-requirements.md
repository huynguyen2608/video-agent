# 01 — Yêu cầu sản phẩm

## 1. Tầm nhìn

Video Agent Desktop là ứng dụng Windows-first giúp người sáng tạo xử lý video mà họ sở hữu hoặc có quyền sử dụng: nhập video, phiên âm, dịch, tạo phụ đề/lồng tiếng, biên tập, tạo phiên bản ngắn và chuẩn bị nội dung đăng lên YouTube, Facebook và TikTok.

Ứng dụng phải hoạt động tốt với video ngắn lẫn dài, có khả năng khôi phục tác vụ sau khi lỗi hoặc đóng ứng dụng, và không bắt buộc dùng AI đám mây.

## 2. Nhóm người dùng

- Người làm nội dung cá nhân, ưu tiên thao tác đơn giản và chi phí thấp.
- Nhóm bản địa hóa video Việt–Anh–Trung, cần timeline và kiểm soát bản dịch.
- Người vận hành số lượng lớn, cần hàng đợi, preset và báo cáo lỗi.

## 3. Luồng chính

1. **Tạo dự án và chọn đầu vào**:
   - `Tải từ URL`: dán URL Douyin/Bilibili, xem thông tin rồi chọn chất lượng để tải.
   - `Import từ máy`: chọn một hoặc nhiều video có sẵn và đi thẳng đến kiểm tra media, không khởi tạo downloader.
2. **Kiểm tra nguồn**: xem metadata, dung lượng, thời lượng, quyền sử dụng; chỉ hiển thị lựa chọn chất lượng tải khi đầu vào là URL.
3. **Phân tích media**: đọc codec, phát hiện track âm thanh/phụ đề, cảnh, khoảng im lặng và vùng chữ.
4. **Tạo transcript**: ưu tiên phụ đề có sẵn; nếu không có thì nhận dạng giọng nói.
5. **Dịch và biên tập lời**: dịch Việt/Anh, giữ timestamp, glossary và cho phép sửa thủ công.
6. **Tạo đầu ra ngôn ngữ**: burn-in/soft subtitle và/hoặc TTS; trộn nhạc nền với ducking.
7. **Biên tập hình ảnh**: crop, resize, tốc độ, khung, logo, làm mờ/che vùng chữ cũ và chỉnh màu.
8. **Kiểm tra trước xuất**: cảnh báo lệch tiếng, tràn chữ, đoạn thiếu dịch, clipping âm thanh và dung lượng.
9. **Xuất**: video đầy đủ, video ngắn 50–300 giây, phụ đề rời và gói nội dung đăng bài.

## 4. Yêu cầu chức năng

### 4.1. Nhập và tải video

- Màn hình đầu tiên có hai hành động chính cùng mức ưu tiên: **Tải từ URL** và **Import video từ máy**.
- Hỗ trợ URL Douyin, Bilibili; hỗ trợ import MP4, MOV, MKV, WebM và các định dạng FFmpeg đọc được.
- Hiển thị tiêu đề, thumbnail, tác giả, thời lượng, chất lượng khả dụng và dung lượng ước tính.
- Cho phép chọn video/audio/subtitle; tiếp tục tải khi gián đoạn; giới hạn băng thông.
- Lưu URL nguồn, ngày nhập, điều kiện cấp phép do người dùng xác nhận và metadata gốc.
- Adapter nguồn tách biệt để thay thế khi website thay đổi.
- Nếu nguồn yêu cầu đăng nhập/cookie, giải thích rõ và không thu thập thông tin đăng nhập trực tiếp.

#### Nhánh import từ máy

- Hỗ trợ nút chọn tệp, kéo-thả và “Mở bằng Video Agent” từ hệ điều hành.
- Cho phép import nhiều tệp vào hàng đợi; mỗi tệp tạo project riêng hoặc ghép thành một project theo lựa chọn của người dùng.
- Sau khi chọn tệp, chạy FFprobe, kiểm tra tệp có đọc được, codec, thời lượng, rotation, CFR/VFR, track audio và subtitle.
- Mặc định **liên kết tới tệp gốc** để tiết kiệm ổ đĩa; có tùy chọn **sao chép vào project** để dễ di chuyển dự án.
- Không sửa hoặc ghi đè tệp gốc. Nếu tệp bị di chuyển, ứng dụng cho phép tìm và liên kết lại.
- Nếu tệp đã có subtitle/audio phù hợp, cho phép chọn dùng trực tiếp và bỏ qua STT/tách âm thanh.
- Sau bước kiểm tra, chuyển thẳng tới `Lời thoại`; không hiển thị trạng thái tải xuống hoặc yêu cầu kết nối mạng.

### 4.2. Media và dự án dài

- Dùng bản proxy nhẹ để preview, giữ media gốc cho lúc render.
- Chia **tác vụ phân tích** thành đoạn 10–15 phút ở điểm im lặng/cắt cảnh; không cắt vật lý video gốc nếu không cần.
- Mỗi đoạn có trạng thái, checksum và cache riêng; chạy lại chỉ đoạn lỗi.
- Khi ghép phải bảo toàn timestamp, tránh khung hình đen, tiếng nổ và lệch A/V.

### 4.3. Âm thanh và lời thoại

- Tắt/xóa track âm thanh, tách audio, normalize loudness và giảm nhiễu tùy chọn.
- Tách giọng và nhạc nền là tính năng nâng cao, có preview chất lượng.
- Nhận dạng lời nói có timestamp theo câu/từ, nhận diện ngôn ngữ và tùy chọn phân vai người nói.
- Cho phép nhập/xuất SRT, VTT, ASS và transcript dạng JSON.

### 4.4. Dịch và phụ đề

- Ngôn ngữ đích: tiếng Việt và tiếng Anh; kiến trúc cho phép mở rộng.
- Giữ timestamp gốc, nhưng cho phép tự điều chỉnh ngắt dòng và tốc độ đọc.
- Glossary theo dự án, khóa tên riêng, bộ nhớ dịch và cảnh báo câu chưa chắc chắn.
- Trình sửa timeline: waveform, tìm/thay thế, split/merge cue, kéo thời gian, undo/redo.
- Style preset; font, màu, viền, bóng, nền, căn chỉnh và safe area.
- Kéo trực tiếp vùng phụ đề trên preview; hỗ trợ style khác nhau theo speaker.
- Che phụ đề cũ bằng crop, blur, mask hoặc inpaint tùy chất lượng và quyền sử dụng.

### 4.5. Lồng tiếng

- Chọn Việt/Anh, giọng nam/nữ và một số giọng phổ biến của nhà cung cấp đã cấu hình.
- Nghe thử một câu trước khi tạo toàn bộ; điều chỉnh tốc độ, cao độ, gain và khoảng nghỉ.
- Fit-to-segment: ưu tiên sửa nhịp/ngắt câu; time-stretch trong giới hạn nhỏ để tránh giọng méo.
- Trộn giọng với nhạc nền, ducking tự động, fade và kiểm tra clipping.
- Chế độ thư viện/cục bộ và dịch vụ AI; hiển thị chi phí, quyền dữ liệu và giấy phép giọng.

### 4.6. Biên tập video

- Trim/split, crop, rotate, scale, đổi tỷ lệ 16:9/9:16/1:1, tốc độ và freeze frame.
- Thêm khung, nền mờ, logo hợp pháp, intro/outro, text và ảnh phủ.
- Chỉnh sáng/tương phản/bão hòa, LUT tùy chọn, giảm rung và giảm nhiễu ở giai đoạn sau.
- Preset xuất theo nền tảng; không quảng bá chỉnh sửa này như cách né bản quyền.

### 4.7. Video ngắn

- Độ dài cấu hình trong khoảng 50–300 giây.
- Chọn thủ công đoạn trên timeline hoặc nhận gợi ý đoạn nổi bật.
- Auto-reframe theo chủ thể, tạo hook/title card, caption lớn và CTA tùy chọn.
- Người dùng duyệt đoạn chọn và khung hình dọc trước khi render.

### 4.8. Gói xuất bản

Mỗi lần xuất tạo một thư mục:

```text
project-export/
  full-video.mp4
  short-video.mp4
  subtitles.vi.srt (nếu có)
  subtitles.en.srt (nếu có)
  publish-content.md
  export-report.json
```

`publish-content.md` gồm tiêu đề, mô tả, hashtag, chapter và các phiên bản riêng cho YouTube/Facebook/TikTok. Nội dung do AI tạo chỉ dùng transcript/tóm tắt đã cache, không gửi video lên mô hình ngôn ngữ.

### 4.9. Điều phối tác vụ và khả năng quan sát

- Job Center dùng chung cho import/probe, tải, proxy, STT, dịch, TTS và render.
- Mỗi job có phần trăm, thời gian dự kiến, tài nguyên, chi phí, tạm dừng/hủy/chạy lại và lỗi bằng ngôn ngữ dễ hiểu.
- Autosave và checkpoint theo segment; mở lại ứng dụng có thể tiếp tục từ bước cuối hoàn tất.
- Chế độ xem log kỹ thuật chỉ xuất hiện khi người dùng mở “Chi tiết”.

### 4.10. Kiểm tra chất lượng trước xuất

- Phát hiện cue trống/trùng/overlap, chữ vượt vùng an toàn, tốc độ đọc quá nhanh và font thiếu ký tự.
- Kiểm tra A/V sync, audio clipping, khoảng im lặng bất thường, frame đen và dung lượng ổ đĩa.
- Có preview ngẫu nhiên các đoạn đầu/giữa/cuối và đoạn nối segment.
- Không cho xuất âm thầm khi có lỗi nghiêm trọng; người dùng có thể bỏ qua cảnh báo không nghiêm trọng.

## 5. Yêu cầu phi chức năng

- Windows 10/11 trước; macOS sau khi pipeline ổn định.
- Không khóa giao diện khi tải, phân tích hoặc render.
- Tự lưu dự án; resume sau crash; log dễ hiểu; nút hủy cho từng job.
- Có ước tính thời gian, dung lượng đĩa, VRAM/RAM và chi phí AI.
- Secret lưu bằng kho thông tin đăng nhập của hệ điều hành, không ghi vào project/log.
- Có chế độ offline hoàn toàn sau khi cài đủ model.
- Render phải tái lập được từ file dự án và preset.
- Giao diện có khả năng tìm kiếm cài đặt, phóng to chữ và dùng bàn phím cho thao tác timeline chính.

## 6. Tiêu chí hoàn thành MVP

- Một video 30 phút có thể đi hết luồng mà không cần thao tác dòng lệnh.
- Khi một đoạn phiên âm lỗi, chỉ đoạn đó chạy lại.
- Người dùng sửa được mọi câu dịch và xem preview đúng vị trí.
- Hai video đầu ra phát đúng tiếng/hình và file content mở được.
- Trước mọi gọi AI trả phí đều có ước tính và xác nhận theo cấu hình người dùng.
- Import video local hoạt động không cần mạng và không tạo bản sao nếu chọn chế độ liên kết.
