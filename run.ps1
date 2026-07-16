$ErrorActionPreference = "Stop"

$bundledPython = "C:\Users\Admin\.cache\codex-runtimes\codex-primary-runtime\dependencies\python\python.exe"

if (Get-Command python -ErrorAction SilentlyContinue) {
    python -m video_agent @args
} elseif (Test-Path $bundledPython) {
    & $bundledPython -m video_agent @args
} else {
    Write-Error "Không tìm thấy Python. Hãy cài Python 3.11+ và chạy: pip install -r requirements.txt"
}
