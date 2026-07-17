# Đóng gói Windows

## Điều kiện

- Chạy ứng dụng và pipeline đầy đủ ít nhất một lần trên máy build.
- Cài Python 3.11 hoặc phiên bản đã được dự án kiểm tra, cùng Visual C++ Runtime.
- FFmpeg phải được phát hiện bởi ứng dụng qua `imageio-ffmpeg` hoặc cấu hình hiện có.

## Tạo bản chạy độc lập

Trong PowerShell tại thư mục dự án, chạy:

```powershell
.\build-installer.ps1
```

Script cài dependency build rồi tạo thư mục `dist/Video Agent Desktop/`. Chạy
`Video Agent Desktop.exe` trong thư mục này để kiểm tra trên một máy Windows khác.

## Tạo file cài đặt

Sau khi bản `dist` hoạt động, dùng Inno Setup hoặc NSIS để tạo installer. Installer
nên cài cả thư mục `dist/Video Agent Desktop`, tạo shortcut Start Menu/Desktop và không
đưa cookie, project cache hay model cá nhân của máy build vào gói.

Không chạy build trước khi pipeline đã được kiểm tra; PyInstaller chỉ đóng gói dependency
hiện có, không thể thay thế việc kiểm tra codec/driver trên máy đích.
