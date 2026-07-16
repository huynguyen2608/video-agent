# Video Agent Desktop

Tài liệu đặc tả cho ứng dụng desktop xử lý, bản địa hóa và xuất bản video từ Douyin/Bilibili hoặc tệp cục bộ.

> Trạng thái: **giai đoạn phân tích — chưa triển khai mã nguồn**.

> Trạng thái hiện tại: **MVP desktop 0.1 đang được triển khai**. Import local, preview, lưu/mở project và khung workflow đã hoạt động; các media/AI adapter tiếp tục được nối theo roadmap.

## Chạy MVP

Trên Windows, cách khuyến nghị là nhấp đúp `run.bat` hoặc chạy:

```bat
run.bat
```

Launcher này không bị ảnh hưởng bởi PowerShell Execution Policy.

Nếu PowerShell cho phép chạy script, cũng có thể dùng:

```powershell
.\run.ps1
```

Nếu PowerShell báo `running scripts is disabled`, không cần thay đổi chính sách bảo mật của máy; hãy dùng `run.bat`.

Kiểm tra nhanh môi trường mà không mở ứng dụng:

```bat
run.bat --check
```

### Git Bash

```bash
cd /c/Users/Admin/Desktop/video-agent
./run.sh
```

Kiểm tra nhanh:

```bash
./run.sh --check
```

`run.sh` và `run.bat` chỉ chọn Python hệ thống khi bản Python đó có PySide6; nếu không, chúng tự chuyển sang runtime đóng gói sẵn.

Hoặc với môi trường Python đã cài PySide6:

```powershell
python -m video_agent
```

MVP hiện có:

- Import bằng hộp chọn tệp hoặc kéo-thả; liên kết tới tệp gốc và không ghi đè.
- Preview video bằng Qt Multimedia và đọc thời lượng/dung lượng cơ bản.
- FFmpeg 7.1 được tự động phát hiện qua `imageio-ffmpeg`; PyAV probe codec, kích thước, FPS, audio và container thật.
- Sáu màn hình theo pipeline đã đặc tả, cấu hình Offline/AI và Quality Gate ban đầu.
- Lưu/mở project `.videoagent.json`, autosave khi project đã có đường dẫn.
- Import SRT, chỉnh timestamp/nội dung bằng bảng timeline, kiểm tra overlap và xuất SRT UTF-8.
- Media engine đã có API tạo proxy H.264/AAC và tách WAV mono 16 kHz để nối STT.
- Job Center chạy tạo proxy/tách audio ở thread nền, hiển thị tiến độ, hỗ trợ hủy và cache artifact theo project.
- Downloader, FFmpeg, STT, dịch và TTS có điểm nối rõ ràng nhưng chưa tạo kết quả giả khi engine chưa được cấu hình.

## Bộ tài liệu

1. [Yêu cầu sản phẩm](docs/01-product-requirements.md)
2. [Phân tích giao diện tham khảo](docs/02-reference-ui-analysis.md)
3. [Kiến trúc và luồng xử lý](docs/03-architecture.md)
4. [Chiến lược AI và tiết kiệm quota](docs/04-ai-and-cost-strategy.md)
5. [An toàn, bản quyền và tuân thủ](docs/05-compliance.md)
6. [Lộ trình phát triển](docs/06-roadmap.md)
7. [Các quyết định cần chốt](docs/07-open-decisions.md)

## Mục tiêu MVP

- Chọn một trong hai đầu vào ngang hàng: dán URL Douyin/Bilibili để tải, hoặc import video có sẵn trên máy để bỏ qua hoàn toàn bước tải.
- Kiểm tra media/metadata và tạo proxy; không sao chép tệp lớn nếu người dùng chọn liên kết tới tệp gốc.
- Tách âm thanh, nhận dạng lời nói, dịch Việt/Anh, sửa phụ đề bằng timeline.
- Tạo phụ đề có thể đổi vùng hiển thị; che vùng phụ đề cũ khi người dùng có quyền chỉnh sửa.
- Tạo lồng tiếng Việt/Anh, trộn với nhạc nền và cho phép nghe thử.
- Biên tập cơ bản: cắt, tốc độ, crop/resize, khung, logo, âm lượng và màu sắc.
- Xuất video đầy đủ, video dọc ngắn 50–300 giây và gói nội dung đăng bài.
- Ưu tiên xử lý cục bộ; AI đám mây là tùy chọn và luôn hiển thị ước tính chi phí trước khi chạy.

## Trình tự triển khai đã chốt

1. Hoàn thiện và duyệt bộ đặc tả `.md`.
2. Dựng desktop shell, project schema, hai nhánh nhập liệu và Job Center.
3. Nối FFmpeg/FFprobe, preview/proxy và pipeline phụ đề.
4. Nối STT, dịch, TTS qua adapter local/cloud.
5. Hoàn thiện timeline, video ngắn, kiểm tra chất lượng và gói xuất bản.

## Ngoài phạm vi

- Không cam kết né Content ID hoặc các hệ thống nhận diện bản quyền.
- Không cung cấp tính năng thay đổi fingerprint nhằm che giấu nội dung vi phạm.
- Không tự động đăng lên nền tảng trong MVP.
- Không huấn luyện hoặc sao chép giọng nói của người thật khi chưa có sự đồng ý.
