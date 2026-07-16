# 06 — Lộ trình phát triển

## Trạng thái triển khai hiện tại

- Giai đoạn 0 và các hạng mục chính của giai đoạn 1–3 đã có trong MVP: nhập local/URL, Job Center, probe/proxy, STT, dịch local, phụ đề ASS, lồng tiếng local, biên tập cơ bản, Quality Gate và gói xuất ba tệp.
- Video dài được chia audio theo đoạn tối đa 15 phút cho STT; timestamp được cộng bù khi ghép transcript.
- Giai đoạn 4 và backlog vẫn là hướng phát triển tiếp theo: batch queue, resume render theo đoạn, quản lý model/driver sâu hơn, telemetry opt-in, accessibility và các provider mở rộng.
- Các tính năng liên quan đến Content ID, che giấu fingerprint hay né bản quyền không nằm trong phạm vi sản phẩm.

## Giai đoạn 0 — Chốt đặc tả và prototype UI

- Chốt hệ điều hành, mức offline, phần cứng mục tiêu và provider.
- Wireframe 6 bước, timeline và Job Center.
- Spike kỹ thuật: import local, proxy/preview, FFmpeg filter graph, downloader adapter và STT một đoạn.
- Định nghĩa project schema, job protocol và benchmark video mẫu.

**Điều kiện qua giai đoạn:** người dùng duyệt workflow; spike xử lý được video ngang/dọc và resume job.

## Giai đoạn 1 — MVP nhập và phụ đề

- Tạo/mở dự án; hai lựa chọn rõ ràng `Tải từ URL` và `Import video từ máy`.
- Import bằng file picker/kéo-thả, link/copy, probe track và relink tệp bị di chuyển.
- Probe, tải, proxy, preview, job queue và autosave.
- Tách audio, STT local, import/export SRT/VTT/ASS.
- Dịch Việt/Anh, glossary, timeline cue và style/move subtitle.
- Render video đầy đủ với subtitle và report.
- Cost Planner, preset Offline/Tiết kiệm/Cân bằng/Chất lượng cao và Quality Gate nền tảng.

## Giai đoạn 2 — Lồng tiếng và audio

- TTS adapter, voice browser, preview một câu và cache.
- Fit duration, trộn nhạc nền, ducking, loudness QC.
- Tách voice/music như tính năng tùy chọn có cảnh báo chất lượng.
- Xử lý video dài theo segment và resume từng đoạn.

## Giai đoạn 3 — Biên tập và video ngắn

- Crop/resize/speed/frame/overlay/color và mask vùng subtitle cũ.
- Scene detection, chọn highlight, auto-reframe và preset dọc.
- Xuất full + short 50–300 giây + content `.md`.
- QC trước xuất, preset nền tảng và ước tính dung lượng.

## Giai đoạn 4 — Production hardening

- Cài đặt/cập nhật model, kiểm tra GPU/driver và fallback CPU.
- Crash recovery, telemetry opt-in, log redaction và migration schema.
- Batch queue, preset chia sẻ, kiểm thử hiệu năng và accessibility.
- macOS feasibility nếu có nhu cầu.

## Backlog sau MVP

- Nhận diện speaker nâng cao, nhiều track ngôn ngữ.
- Keyframe mask/inpaint theo chuyển động.
- Plugin provider, watch folder và render farm cục bộ.
- Đăng bài qua API chính thức sau khi có cơ chế OAuth/quyền rõ ràng.
- Collaboration/review, nhưng không làm trước khi mô hình project đơn máy ổn định.

## Thứ tự ưu tiên

1. Độ tin cậy của project/job/cache.
2. Timeline phụ đề và kiểm soát thủ công.
3. Chất lượng đồng bộ tiếng–hình.
4. Chi phí và riêng tư.
5. Hiệu ứng hình ảnh nâng cao.

## Thứ tự triển khai trong mã nguồn

1. Project schema + SQLite migration + filesystem layout.
2. Import local + probe + link/copy/relink; đây là đường đi đầu tiên để kiểm thử pipeline không phụ thuộc website.
3. Job Center + persistence + cancel/resume.
4. Proxy/preview và timeline subtitle.
5. Downloader adapters Douyin/Bilibili.
6. STT/dịch/TTS adapters và Cost Planner.
7. Render/QC/full-short-content package.
