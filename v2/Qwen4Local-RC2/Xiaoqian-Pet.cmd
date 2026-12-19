@echo off
setlocal
cd /d "%~dp0" || exit /b 1
if not exist ".venv\Scripts\pythonw.exe" (
  echo Missing Qwen4Local Python environment. Read docs\XIAOQIAN_SHELL.md.
  pause
  exit /b 1
)
start "" ".venv\Scripts\pythonw.exe" -I -B -X utf8 "src\xq_shell.py"
