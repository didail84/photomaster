@echo off
REM Fabrique PhotoMaster.exe (dossier dist\PhotoMaster) avec PyInstaller.
REM A lancer apres Installer_Windows.bat.
cd /d "%~dp0"
call .venv\Scripts\activate.bat
pip install pyinstaller
pyinstaller --noconfirm photomaster.spec
echo.
echo Le logiciel est dans dist\PhotoMaster\PhotoMaster.exe
pause
