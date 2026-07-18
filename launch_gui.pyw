"""Double-click GUI entry point for Video Agent Desktop.

This is deliberately a .pyw file: Windows starts it without a terminal window.
The companion VBS launcher selects the bundled Python runtime so it always uses
the same dependency environment as this project.
"""
from __future__ import annotations

import ctypes
from pathlib import Path
import sys
import traceback


ROOT = Path(__file__).resolve().parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


def show_error(message: str) -> None:
    ctypes.windll.user32.MessageBoxW(
        None,
        message,
        "Video Agent Desktop - Không thể khởi động",
        0x10,
    )


try:
    from video_agent.app import run
except Exception as error:
    show_error(
        "Không thể nạp ứng dụng. Hãy kiểm tra thư viện Python đã được cài.\n\n"
        f"Chi tiết: {error}\n\n{traceback.format_exc(limit=2)}"
    )
    raise SystemExit(1)


raise SystemExit(run())
