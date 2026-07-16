# 03 — Kiến trúc và luồng xử lý

## 1. Nguyên tắc

- **Local-first**: decode, encode, cắt ghép, phụ đề và phần lớn phân tích chạy trên máy.
- **Pipeline theo job**: mỗi bước có input/output/cache/checksum rõ ràng.
- **Không phá hủy**: thay đổi lưu thành chỉ dẫn; media gốc không bị ghi đè.
- **Adapter**: nguồn tải, STT, dịch, TTS và LLM có interface chung để thay nhà cung cấp.
- **Duyệt trước chi phí**: cloud job không tự chạy khi vượt ngân sách.

## 2. Kiến trúc đề xuất

```text
Desktop UI
  ├─ Project & Timeline
  ├─ Preview/Proxy
  └─ Job Center
          │
Local Orchestrator
  ├─ Input adapters (Douyin/Bilibili/Local file)
  ├─ Media engine (FFmpeg/FFprobe)
  ├─ Speech & subtitle engine
  ├─ Translation/TTS adapters
  ├─ Highlight/content engine
  └─ Export/QC engine
          │
Storage
  ├─ SQLite: project, jobs, cue, settings
  ├─ Project files: source/proxy/cache/output
  └─ OS credential vault: API keys
```

## 3. Stack khuyến nghị

- **Desktop shell**: Tauri + React/TypeScript để gói nhẹ, UI linh hoạt và gọi sidecar.
- **Worker xử lý**: Python sidecar cho speech/audio/ML; tiến tới Rust cho phần cần tối ưu sau khi đo hiệu năng.
- **Media**: FFmpeg/FFprobe; filter graph được sinh từ project, không nối lệnh tùy tiện.
- **Dữ liệu**: SQLite + file manifest JSON có phiên bản schema.
- **Queue**: local persistent job table; process worker tách khỏi UI.
- **Preview**: proxy H.264/AAC độ phân giải thấp và thumbnail/waveform cache.

Lựa chọn Electron chỉ hợp lý nếu tốc độ phát triển và hệ sinh thái Node quan trọng hơn kích thước RAM/bộ cài. Không nên viết cả pipeline media bằng UI process.

## 4. Pipeline chi tiết

### Nhập

Hai nhánh hội tụ tại artifact `SourceMedia`:

```text
URL → source adapter → metadata/quyền → download → checksum ┐
                                                           ├→ SourceMedia → probe → proxy
Local file → validate → link hoặc copy → checksum ─────────┘
```

Nhánh local không gọi downloader, không yêu cầu mạng và không sao chép nếu project dùng đường dẫn liên kết. `SourceMedia` lưu thêm `origin_type`, `original_path/url`, `managed_copy` và trạng thái liên kết.

### Lời thoại và dịch

`subtitle có sẵn? → chuẩn hóa` hoặc `audio → VAD → STT → cue alignment`

Sau đó:

`cue nguồn → glossary/TM → dịch → kiểm tra độ dài → duyệt → SRT/ASS`

### Lồng tiếng

`cue đã duyệt → chia câu TTS → cache theo hash → fit duration → mix/duck → QC`

### Render

`project edits + subtitle + audio mix → filter graph → encode → verify → package`

### Video ngắn

`transcript + scene/audio signals → candidates → người dùng chọn → auto-reframe → render`

## 5. Chiến lược video dài

- Chia **audio dùng cho STT/TTS** thành đoạn khoảng 10–15 phút, ưu tiên ranh giới im lặng.
- Giữ overlap ngắn để không mất từ, rồi loại trùng dựa trên timestamp.
- Render cuối có thể phân đoạn tại keyframe nếu cần, nhưng ưu tiên một filter graph để tránh sai khác màu/âm lượng.
- Mỗi artifact đặt tên bằng hash của input + settings; thay style subtitle không làm chạy lại STT/dịch/TTS.
- Kiểm tra dung lượng đĩa trước khi tạo proxy, stem và output.

## 6. Mô hình dữ liệu tối thiểu

- `Project`: nguồn, ngôn ngữ, quyền sử dụng, preset, ngân sách.
- `MediaAsset`: origin type, path/URL, managed-copy flag, hash, codec, duration, stream và trạng thái liên kết.
- `Job`: type, dependency, progress, status, error, cost.
- `TranscriptCue`: start/end, source text, speaker, confidence.
- `TranslationCue`: language, text, revision, approved.
- `VoiceSegment`: provider, voice, parameters, cache path.
- `EditDecision`: trim, speed, crop, mask, overlay, keyframe.
- `ExportPreset` và `ExportArtifact`.

## 7. Khôi phục và kiểm thử

- Ghi trạng thái job theo transaction; file tạm chỉ đổi tên thành artifact sau khi hoàn tất.
- Khi khởi động, dò job dở dang và đưa về “có thể tiếp tục”.
- Test bằng video ma trận: ngang/dọc, CFR/VFR, mono/stereo, có/không sub, 1 phút/30 phút/2 giờ.
- Golden tests cho subtitle timing, filter graph, loudness và package đầu ra.
- Integration tests riêng cho import local: đường dẫn Unicode/dấu cách, tệp bị di chuyển, read-only, VFR, nhiều audio/subtitle track và file hỏng.

## 8. Các module bổ sung đã chốt

- `MediaRelinker`: tìm lại tệp local bị di chuyển bằng hash/kích thước/thời lượng.
- `CapabilityDetector`: kiểm tra FFmpeg, GPU, RAM, disk và model local trước khi lập kế hoạch.
- `CostPlanner`: dry-run pipeline và áp hard budget.
- `QualityGate`: gom kiểm tra subtitle, audio, video và package trước xuất.
- `PresetManager`: preset nhanh/cân bằng/chất lượng/offline và preset theo nền tảng.
- `AuditReport`: nguồn, quyền sử dụng, provider, model, asset và các bước biến đổi.
