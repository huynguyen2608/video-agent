# Nguồn Douyin và Bilibili

## Mục tiêu

Tab **Nguồn** cho phép chọn `Tự động`, `Douyin` hoặc `Bilibili`.  Một URL
được kiểm tra đúng adapter trước khi tải, nhưng sau khi có tệp media cả hai
nền tảng dùng chung pipeline phụ đề, dịch, lồng tiếng, biên tập và xuất.

## Luồng chung

1. Người dùng chọn nền tảng hoặc để ứng dụng tự nhận diện URL.
2. Ứng dụng dùng `yt-dlp` lấy metadata: tiêu đề, kênh/tác giả, thời lượng,
   thumbnail và extractor.
3. Metadata hợp lệ được hiển thị, sau đó tệp video/audio được tải và FFmpeg
   ghép khi cần.
4. Kết quả được probe, ghi `download_manifest.jsonl`, nạp preview và chuyển
   sang biên tập.

## Cookie tách riêng

- Douyin và Bilibili dùng hai `cookies.txt` Netscape khác nhau trong vùng dữ
  liệu ứng dụng; không lưu cookie trong project hay manifest.
- Cookie Douyin thường cần cho kiểm tra/tải. Bilibili có thể tải nội dung
  công khai không đăng nhập, nhưng cookie Bilibili hợp lệ có thể cần cho chất
  lượng cao hơn hoặc nội dung mà tài khoản được phép xem.
- Không hỗ trợ nội dung trả phí, DRM hoặc bị giới hạn khu vực.

## Khả năng Bilibili tham chiếu

Repo `BilibiliVideoDownload` (MIT) xử lý BV/AV, EP/SS, nhiều phần (P), DASH
video/audio, cover, subtitle và danmaku. Video Agent giữ `yt-dlp` làm engine
tải vì nó được cập nhật thường xuyên hơn; các tính năng riêng nên bổ sung theo
thứ tự: chọn P/chất lượng, import subtitle Bilibili, rồi danmaku tùy chọn.

## Discovery và chất lượng tải hiện có

- Khi chọn **Bilibili**, khu khám phá hiển thị video thịnh hành và tìm kiếm video công khai; kết quả được lưu snapshot JSONL và có thể chuyển thẳng vào ô tải.
- Adapter dùng các endpoint web công khai theo chế độ best-effort. Bilibili có thể đổi endpoint, giới hạn vùng hoặc yêu cầu đăng nhập; lỗi được báo rõ trong Job Center thay vì cố vượt kiểm soát truy cập.
- Người dùng chọn giới hạn chất lượng 1080p, 720p hoặc 480p trước khi tải. Nếu nguồn không có đúng mức đã chọn, downloader chọn stream công khai phù hợp nhất thấp hơn.
- URL có `?p=` vẫn được chuyển nguyên vẹn sang downloader để chọn phần cụ thể khi Bilibili/yt-dlp hỗ trợ.

Repo tham chiếu không có module tìm video/hot list tương đương Douyin, vì vậy
khám phá Douyin vẫn là khu vực độc lập.
