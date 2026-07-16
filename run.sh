#!/usr/bin/env bash
set -u

cd "$(dirname "$0")" || exit 1

BUNDLED_PYTHON="/c/Users/Admin/.cache/codex-runtimes/codex-primary-runtime/dependencies/python/python.exe"

if command -v python >/dev/null 2>&1 && python -c 'import PySide6, imageio_ffmpeg, av, yt_dlp, faster_whisper, transformers, torch, sentencepiece, piper' >/dev/null 2>&1; then
  exec python -m video_agent "$@"
fi

if [[ -x "$BUNDLED_PYTHON" ]] && "$BUNDLED_PYTHON" -c 'import PySide6, imageio_ffmpeg, av, yt_dlp, faster_whisper, transformers, torch, sentencepiece, piper' >/dev/null 2>&1; then
  exec "$BUNDLED_PYTHON" -m video_agent "$@"
fi

echo "[LOI] Khong tim thay Python co PySide6, imageio-ffmpeg va PyAV." >&2
echo "Hay chay: pip install -r requirements.txt" >&2
exit 1
