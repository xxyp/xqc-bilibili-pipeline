@echo off
setlocal
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
  echo Python environment not found. Run setup first.
  exit /b 1
)
".venv\Scripts\python.exe" -m xqc_downloader --config "config.json" run %*
endlocal
