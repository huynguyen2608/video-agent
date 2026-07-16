# 02 — Phân tích giao diện tham khảo

## 1. Những gì hai ảnh đang thể hiện

Hai ảnh là giao diện desktop nền tối, bố cục ba cột:

- **Trên cùng**: tab nguồn, đường dẫn, nút ghép/xuất/dừng, trạng thái GPU/RAM, log và hàng đợi.
- **Bên trái**: codec, blur zone, tốc độ, watermark, crop/zoom, viền, hiệu ứng và chữ phủ.
- **Ở giữa**: preview video và thanh phát.
- **Bên phải**: bật phụ đề, dịch máy/API key, kiểu phụ đề, danh sách câu, TTS và âm thanh.
- Một hộp thoại riêng cho phép chọn nhiều preset màu/font phụ đề.

## 2. Điểm nên kế thừa

- Preview luôn hiện ở trung tâm, giúp thấy ngay tác động của chỉnh sửa.
- Các công tắc cho phép bật/tắt từng hiệu ứng nhanh.
- Preset phụ đề trực quan, giảm thời gian cấu hình font/màu.
- Có log, tiến độ, GPU/RAM và nút dừng cho tác vụ dài.
- Blur zone dạng danh sách phù hợp khi video có nhiều vùng chữ cần che.

## 3. Điểm cần cải thiện

- Mật độ điều khiển quá cao; chữ nhỏ, nhiều màu trạng thái và khó biết bước tiếp theo.
- Tải, biên tập, dịch và xuất nằm cùng màn hình nên trạng thái dự án khó hiểu.
- Thiếu timeline nhiều track; việc chỉnh cue phụ đề và đồng bộ giọng sẽ khó chính xác.
- API key xuất hiện ngay trong panel làm việc, tăng nguy cơ lộ secret và tạo cảm giác kỹ thuật.
- Nhiều toggle không cho biết phụ thuộc, chi phí, thời gian hoặc xung đột với tùy chọn khác.
- Log kỹ thuật chiếm vị trí quan trọng; nên thu gọn và chuyển lỗi thành hướng dẫn xử lý.
- Chưa thấy undo/redo, so sánh trước/sau, autosave, checkpoint hay resume theo đoạn.
- Chưa có màn hình kiểm tra chất lượng trước khi xuất.

## 4. Đề xuất kiến trúc giao diện

### Thanh điều hướng dự án

```text
Nguồn  →  Lời thoại  →  Dịch  →  Phụ đề & Giọng  →  Biên tập  →  Xuất
```

Mỗi bước có trạng thái: chưa chạy, đang chạy, cần duyệt, hoàn tất hoặc lỗi.

Tại bước `Nguồn`, hiển thị hai thẻ lớn:

```text
┌ Tải từ Douyin/Bilibili ┐   ┌ Import video từ máy ┐
│ Dán URL, chọn chất lượng│   │ Chọn tệp hoặc kéo-thả│
└─────────────────────────┘   └──────────────────────┘
```

Khi import từ máy, giao diện bỏ qua toàn bộ downloader và chuyển sang màn hình kiểm tra track/codec trước khi vào `Lời thoại`.

### Workspace biên tập

```text
┌ Thư viện / preset ┬──────── Preview ────────┬ Thuộc tính đang chọn ┐
│ Nguồn, cảnh,      │ video + safe area       │ style, vị trí, voice │
│ phụ đề, assets    │ before/after            │ chi phí, cảnh báo    │
├───────────────────┴──────────────────────────┴──────────────────────┤
│ Timeline: video | nhạc nền | lời gốc | lồng tiếng | subtitle       │
└─────────────────────────────────────────────────────────────────────┘
```

### Job Center

- Tải, phiên âm, dịch, TTS và render chạy như các job riêng.
- Hiển thị `%`, thời gian còn lại, tài nguyên, chi phí đã dùng và nút tạm dừng/hủy/chạy lại.
- Log kỹ thuật nằm trong mục “Chi tiết”, không làm nhiễu luồng chính.

## 5. Tính năng UI nên bổ sung

- Kéo thả vùng phụ đề/mask trực tiếp trên video; keyframe khi vị trí thay đổi.
- Waveform và marker cảnh/im lặng.
- So sánh A/B cho audio, dịch và vùng che phụ đề.
- Cảnh báo safe area theo TikTok/Reels/YouTube Shorts.
- Preset “Nhanh”, “Cân bằng”, “Chất lượng cao”, “Offline”.
- Bảng ước tính trước khi chạy: thời gian, dung lượng, quota và tác vụ dùng cloud.
- Command palette/tìm kiếm cài đặt cho người dùng nâng cao.
- Chế độ batch sau MVP, nhưng mỗi video vẫn có project và báo cáo riêng.
- Màn hình “Kiểm tra media” cho phép chọn track âm thanh/phụ đề sẵn có và quyết định liên kết hay sao chép tệp vào project.
- Thanh trạng thái offline/cloud luôn nhìn thấy; không để người dùng vô tình phát sinh chi phí.
- Project dashboard hiển thị các dự án gần đây, file bị mất liên kết và job có thể tiếp tục.
