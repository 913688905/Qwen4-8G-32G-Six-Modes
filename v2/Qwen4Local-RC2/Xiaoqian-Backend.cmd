@echo off
setlocal
set "PYTHONUTF8=1"
cd /d "%~dp0" || exit /b 1
if not exist ".venv\Scripts\python.exe" (
  echo Missing Qwen4Local Python environment.
  exit /b 1
)
".venv\Scripts\python.exe" -B "src\xiaoqian_backend.py" %*
exit /b %errorlevel%
