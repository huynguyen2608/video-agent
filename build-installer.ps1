param(
    [switch]$Clean
)

$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $root

if ($Clean) {
    Remove-Item -Recurse -Force -ErrorAction SilentlyContinue build, dist
}

python -m pip install -r requirements-build.txt
python -m PyInstaller --noconfirm --clean --windowed --name "Video Agent Desktop" `
    --collect-all imageio_ffmpeg `
    --collect-all av `
    --collect-all faster_whisper `
    --collect-all piper `
    --collect-data video_agent `
    video_agent\__main__.py

Write-Host "Da tao ung dung tai: dist\Video Agent Desktop\Video Agent Desktop.exe"
