$ErrorActionPreference = "Stop"

$bundledPython = "C:\Users\Admin\.cache\codex-runtimes\codex-primary-runtime\dependencies\python\python.exe"

if ($args.Count -gt 0 -and $args[0] -eq "--install-deps") {
    if (Get-Command python -ErrorAction SilentlyContinue) {
        & python -m pip install -r requirements.txt
    } elseif (Test-Path $bundledPython) {
        & $bundledPython -m pip install -r requirements.txt
    } else {
        Write-Error "Khong tim thay Python de cai dependency."
    }
    exit $LASTEXITCODE
}

if (Get-Command python -ErrorAction SilentlyContinue) {
    python -m video_agent @args
} elseif (Test-Path $bundledPython) {
    & $bundledPython -m video_agent @args
} else {
    Write-Error "Không tìm thấy Python. Hãy cài Python 3.11+ và chạy: pip install -r requirements.txt"
}
