@echo off
setlocal EnableExtensions
chcp 65001 >nul
cd /d "%~dp0"
title Light TTS Studio v1.6.1

echo ============================================================
echo   Light TTS Studio v1.6.1
echo ============================================================
echo.

rem ------------------------------------------------------------
rem 1. Find Python launcher
rem ------------------------------------------------------------
set "PY_CMD="
where py >nul 2>nul && set "PY_CMD=py"
if not defined PY_CMD (
    where python >nul 2>nul && set "PY_CMD=python"
)
if not defined PY_CMD (
    echo [ERROR] Python was not found.
    echo Please install Python 3.10 or 3.11 and enable "Add Python to PATH".
    goto :fail
)

rem ------------------------------------------------------------
rem 2. Create venv once
rem ------------------------------------------------------------
if not exist ".venv\Scripts\python.exe" (
    echo [1/4] Creating virtual environment...
    %PY_CMD% -m venv .venv
    if errorlevel 1 (
        echo [ERROR] Failed to create .venv.
        goto :fail
    )
) else (
    echo [1/4] Virtual environment already exists. Skip creation.
)

set "VENV_PY=%CD%\.venv\Scripts\python.exe"

rem ------------------------------------------------------------
rem 3. Fast dependency check: DO NOT contact pip when already ready
rem ------------------------------------------------------------
echo [2/4] Checking dependencies...
"%VENV_PY%" -c "import gradio, edge_tts, requests, bs4, pypinyin; import pypinyin_dict" >nul 2>nul
if not errorlevel 1 (
    echo       Dependencies are ready. Skip pip install.
    goto :run_app
)

echo       Missing dependencies. First-run installation is required.
echo.

rem ------------------------------------------------------------
rem 4. Install dependencies with HTTPS mirror fallback
rem    You may override primary source before launch:
rem      set PIP_PRIMARY_INDEX=https://your-mirror/simple
rem ------------------------------------------------------------
if not defined PIP_PRIMARY_INDEX set "PIP_PRIMARY_INDEX=https://pypi.org/simple"
if not defined PIP_FALLBACK_INDEX set "PIP_FALLBACK_INDEX=https://pypi.tuna.tsinghua.edu.cn/simple"

set "PIP_ARGS=--disable-pip-version-check --no-input --retries 2 --timeout 25"

echo [3/4] Installing dependencies from primary index:
echo       %PIP_PRIMARY_INDEX%
"%VENV_PY%" -m pip install %PIP_ARGS% --index-url "%PIP_PRIMARY_INDEX%" -r requirements.txt
if not errorlevel 1 goto :verify_deps

echo.
echo [WARN] Primary PyPI connection failed.
echo        This is usually a network / proxy / TLS connection problem.
echo [3/4] Retrying with fallback index:
echo       %PIP_FALLBACK_INDEX%
"%VENV_PY%" -m pip install %PIP_ARGS% --index-url "%PIP_FALLBACK_INDEX%" -r requirements.txt
if errorlevel 1 (
    echo.
    echo [ERROR] Dependency installation failed on both indexes.
    echo.
    echo Possible causes:
    echo   1. HTTPS / TLS connection is intercepted or unstable.
    echo   2. VPN / proxy can open browser pages but Python does not use it.
    echo   3. Corporate firewall or antivirus is terminating pip TLS traffic.
    echo.
    echo If you use a local HTTP proxy, run before start.bat, for example:
    echo   set HTTPS_PROXY=http://127.0.0.1:7890
    echo   set HTTP_PROXY=http://127.0.0.1:7890
    echo   start.bat
    echo.
    echo Or choose another mirror:
    echo   set PIP_PRIMARY_INDEX=https://mirrors.aliyun.com/pypi/simple/
    echo   start.bat
    goto :fail
)

:verify_deps
echo [3/4] Verifying installed dependencies...
"%VENV_PY%" -c "import gradio, edge_tts, requests, bs4, pypinyin; import pypinyin_dict; print('Dependencies OK')"
if errorlevel 1 (
    echo [ERROR] pip finished but required modules still cannot be imported.
    goto :fail
)

:run_app
echo [4/4] Starting Light TTS Studio...
echo       Open: http://127.0.0.1:7860
echo       Press Ctrl+C to stop.
echo.
"%VENV_PY%" app.py
if errorlevel 1 (
    echo.
    echo [ERROR] app.py exited with an error. See the message above.
    goto :fail
)
goto :eof

:fail
echo.
echo ============================================================
echo Startup failed. The window will stay open for diagnosis.
echo ============================================================
pause
exit /b 1
