# Video Agent Desktop

Tài liệu đặc tả cho ứng dụng desktop xử lý, bản địa hóa và xuất bản video từ Douyin/Bilibili hoặc tệp cục bộ.

> Trạng thái hiện tại: **MVP desktop hoạt động cục bộ**. Pipeline gồm import/tải, STT, dịch, phụ đề, lồng tiếng Việt/Anh, biên tập cơ bản, Quality Gate và xuất gói 3 tệp đã được nối và kiểm thử tự động.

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
- Job Center hiển thị tên job, giai đoạn thực tế, phần trăm, thời gian đã chạy và màu trạng thái đang chạy/hoàn tất/lỗi/đã hủy.
- Downloader adapter dùng `yt-dlp` để kiểm tra metadata và tải URL công khai Douyin/Bilibili qua Job Center; không vượt đăng nhập/DRM.
- Với Douyin yêu cầu fresh cookies, người dùng có thể chủ động chọn đọc phiên Edge/Chrome/Firefox; cookie không được lưu vào project.
- Nếu browser profile không đọc được, có thể chọn `cookies.txt` định dạng Netscape; ứng dụng sao chép file vào vùng dữ liệu riêng và không lưu đường dẫn nguồn vào project.
- Cookie được sao chép vào AppData và ghi nhớ giữa các lần mở ứng dụng; khối cung cấp cookie tự ẩn cho tới khi người dùng chọn `Thay cookie` hoặc cookie lỗi.
- Nút `Tạo từ browser` tự xuất riêng cookie thuộc domain Douyin vào vùng dữ liệu ứng dụng và dùng lại cho các lần sau.
- STT local dùng `faster-whisper small` CPU int8, tự tách audio 16 kHz, VAD bỏ khoảng im lặng, tạo cue có timestamp và cache transcript theo project.
- Trang Lời thoại dùng splitter responsive với kích thước tối thiểu; preview tự hiển thị frame đầu và fallback sang proxy khi codec gốc không phát được.
- URL hợp lệ được kiểm tra và tải trong một thao tác; tải xong ứng dụng tự chuyển sang trang Lời thoại.
- Dịch offline Trung → Việt bằng MarianMT, giữ nguyên timestamp và dùng bộ nhớ dịch theo hash để chỉ dịch lại cue đã thay đổi.
- Tạo ASS theo preset/vị trí, hỗ trợ song ngữ và burn preview H.264/AAC bằng FFmpeg; kết quả tự nạp vào màn hình Lời thoại.
- Bộ xuất tạo `full-video.mp4`, `short-video.mp4` và `publish-content.md`; video ngắn được cắt từ đầu video theo độ dài 50–300 giây và có thể đổi tỉ lệ.
- Video dài hơn 15 phút được tách audio thành từng đoạn tối đa 15 phút để STT cục bộ, sau đó ghép lại timestamp.
- Giọng Piper tiếng Việt và Windows Speech tiếng Anh chạy local, không sử dụng quota; tính khả dụng phụ thuộc model/voice đã cài trên máy.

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
