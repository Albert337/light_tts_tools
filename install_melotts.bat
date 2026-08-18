@echo off
setlocal EnableExtensions
chcp 65001 >nul
cd /d "%~dp0"
title Light TTS - MeloTTS Installer

if not exist ".venv\Scripts\python.exe" (
    echo [ERROR] Base environment not found. Run start.bat first.
    goto :fail
)
set "PY=%CD%\.venv\Scripts\python.exe"
if not defined PIP_PRIMARY_INDEX set "PIP_PRIMARY_INDEX=https://pypi.org/simple"
if not defined PIP_FALLBACK_INDEX set "PIP_FALLBACK_INDEX=https://pypi.tuna.tsinghua.edu.cn/simple"
set "ARGS=--disable-pip-version-check --no-input --retries 2 --timeout 30"

echo Installing MeloTTS optional backend...
"%PY%" -m pip install %ARGS% --index-url "%PIP_PRIMARY_INDEX%" -r requirements-melotts.txt
if errorlevel 1 (
    echo [WARN] Primary index failed. Trying fallback index...
    "%PY%" -m pip install %ARGS% --index-url "%PIP_FALLBACK_INDEX%" -r requirements-melotts.txt
)
if errorlevel 1 goto :fail

"%PY%" setup_melotts.py
if errorlevel 1 goto :fail

echo.
echo MeloTTS backend is ready. Restart start.bat and choose MeloTTS local CPU.
pause
exit /b 0

:fail
echo.
echo [ERROR] MeloTTS installation failed. The window will stay open.
echo Note: MeloTTS also downloads source/model resources from GitHub/Hugging Face,
echo so a working HTTPS route may still be required during first installation.
pause
exit /b 1
