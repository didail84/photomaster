@echo off
cd /d "%~dp0"
if not exist .venv\Scripts\pythonw.exe (
  echo PhotoMaster n'est pas installe : lancez d'abord Installer_Windows.bat
  pause
  exit /b 1
)
start "" ".venv\Scripts\pythonw.exe" "main.py"
