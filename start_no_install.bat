@echo off
setlocal
chcp 65001 >nul
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
  echo [ERROR] .venv not found. Run start.bat or install_deps.bat first.
  pause
  exit /b 1
)
".venv\Scripts\python.exe" -c "import gradio, edge_tts, requests, bs4, pypinyin; import pypinyin_dict" >nul 2>nul
if errorlevel 1 (
  echo [ERROR] Dependencies are incomplete. Run install_deps.bat first.
  pause
  exit /b 1
)
".venv\Scripts\python.exe" app.py
if errorlevel 1 pause
