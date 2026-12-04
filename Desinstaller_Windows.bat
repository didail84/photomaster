@echo off
chcp 65001 >nul
REM Desinstallation de PhotoMaster (Windows).
REM   --garder-donnees : garde etiquettes, visages, chantiers... (pour reinstaller plus tard)
REM   --tout           : met aussi les donnees a la corbeille (apres une sauvegarde .zip dans Documents)
REM Les photos ne sont JAMAIS touchees.
set "PSF=%TEMP%\PhotoMaster_desinstaller.ps1"
copy /y "%~dp0desinstaller.ps1" "%PSF%" >nul
if errorlevel 1 (
  echo Fichier desinstaller.ps1 introuvable a cote de ce fichier.
  pause
  exit /b 1
)
set "OPT="
if /i "%~1"=="--tout" set "OPT=-Tout"
if /i "%~1"=="--garder-donnees" set "OPT=-GarderDonnees"
start "Desinstallation de PhotoMaster" powershell -NoProfile -ExecutionPolicy Bypass -File "%PSF%" -Dossier "%~dp0." %OPT%
exit /b 0
