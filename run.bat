@echo off
setlocal
cd /d "%~dp0"

set "BUNDLED_PYTHON=C:\Users\Admin\.cache\codex-runtimes\codex-primary-runtime\dependencies\python\python.exe"

if /I "%~1"=="--install-deps" goto :install_deps

where python >nul 2>nul
if not errorlevel 1 (
    python -c "import PySide6, imageio_ffmpeg, av, yt_dlp, faster_whisper, transformers, torch, sentencepiece, piper" >nul 2>nul
    if not errorlevel 1 (
        python -m video_agent %*
        goto :done
    )
)

if exist "%BUNDLED_PYTHON%" (
    "%BUNDLED_PYTHON%" -c "import PySide6, imageio_ffmpeg, av, yt_dlp, faster_whisper, transformers, torch, sentencepiece, piper" >nul 2>nul
    if errorlevel 1 goto :missing
    "%BUNDLED_PYTHON%" -m video_agent %*
    goto :done
)

:missing
echo.
echo [LOI] Khong tim thay Python co PySide6, imageio-ffmpeg va PyAV.
echo Hay cai dependency, sau do chay lai:
echo     run.bat --install-deps
echo.
pause
exit /b 1

:install_deps
where python >nul 2>nul
if not errorlevel 1 (
    python -m pip install -r requirements.txt
    goto :done
)
if exist "%BUNDLED_PYTHON%" (
    "%BUNDLED_PYTHON%" -m pip install -r requirements.txt
    goto :done
)
echo [LOI] Khong tim thay Python de cai dependency.
pause
exit /b 1

:done
if errorlevel 1 (
    echo.
    echo Ung dung da dung do co loi. Ma loi: %errorlevel%
    pause
)
endlocal
