@echo off
setlocal
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
  echo Python environment not found. Run setup first.
  exit /b 1
)
".venv\Scripts\python.exe" -m bilibili_uploader %*
endlocal
