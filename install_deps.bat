@echo off
setlocal EnableExtensions
chcp 65001 >nul
cd /d "%~dp0"
title Light TTS - Dependency Installer

if not exist ".venv\Scripts\python.exe" (
    where py >nul 2>nul && (py -m venv .venv) || (python -m venv .venv)
    if errorlevel 1 goto :fail
)
set "PY=%CD%\.venv\Scripts\python.exe"
if not defined PIP_PRIMARY_INDEX set "PIP_PRIMARY_INDEX=https://pypi.org/simple"
if not defined PIP_FALLBACK_INDEX set "PIP_FALLBACK_INDEX=https://pypi.tuna.tsinghua.edu.cn/simple"
set "ARGS=--disable-pip-version-check --no-input --retries 2 --timeout 25"

echo Installing from %PIP_PRIMARY_INDEX% ...
"%PY%" -m pip install %ARGS% --index-url "%PIP_PRIMARY_INDEX%" -r requirements.txt
if not errorlevel 1 goto :ok

echo Primary source failed. Trying %PIP_FALLBACK_INDEX% ...
"%PY%" -m pip install %ARGS% --index-url "%PIP_FALLBACK_INDEX%" -r requirements.txt
if errorlevel 1 goto :fail

:ok
"%PY%" -c "import gradio, edge_tts, requests, bs4, pypinyin; import pypinyin_dict; print('Dependencies OK')"
if errorlevel 1 goto :fail
echo.
echo Installation complete. You can run start.bat now.
pause
exit /b 0

:fail
echo.
echo Installation failed. Please keep this window and inspect the error above.
pause
exit /b 1
