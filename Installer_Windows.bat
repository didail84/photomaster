@echo off
chcp 65001 >nul
title Installation de PhotoMaster
cd /d "%~dp0"
echo ============================================================
echo   Installation de PhotoMaster 3.1 (Windows)
echo ============================================================
echo.

REM ---------------------------------------------------------------- 1. Python
set PY=
where py >nul 2>nul && (py -3.12 -c "import sys" >nul 2>nul && set PY=py -3.12)
if not defined PY (where py >nul 2>nul && (py -3.11 -c "import sys" >nul 2>nul && set PY=py -3.11))
if not defined PY (where py >nul 2>nul && (py -3.13 -c "import sys" >nul 2>nul && set PY=py -3.13))
if not defined PY (where python >nul 2>nul && set PY=python)
if not defined PY (
  echo [ERREUR] Python est introuvable.
  echo Installez Python 3.12 depuis https://www.python.org/downloads/
  echo en cochant "Add python.exe to PATH", puis relancez ce fichier.
  pause
  exit /b 1
)
echo [1/6] Python utilise : %PY%
%PY% --version

REM ---------------------------------------------------------------- 2. environnement
if not exist .venv (
  echo [2/6] Creation de l'environnement Python...
  %PY% -m venv .venv || (echo [ERREUR] Creation de l'environnement impossible. & pause & exit /b 1)
) else (
  echo [2/6] Environnement Python deja present : mise a jour.
)
call .venv\Scripts\activate.bat
python -m pip install --upgrade pip >nul

REM ---------------------------------------------------------------- 3. composants de base
echo [3/6] Installation des composants de base (5 a 10 minutes)...
pip install -r requirements.txt
if errorlevel 1 (
  echo.
  echo [ERREUR] L'installation des composants a echoue.
  echo Verifiez la connexion Internet puis relancez ce fichier.
  echo Si l'erreur revient, faites une capture de cette fenetre.
  pause
  exit /b 1
)

REM ---------------------------------------------------------------- 4. IA (contenu + voix)
echo.
set /p IA="[4/6] Installer l'IA de reconnaissance du contenu et des notes vocales (recommande, environ 1,5 Go) ? [O/n] "
if /i not "%IA%"=="n" (
  pip install "sentence-transformers>=2.7" || echo [ATTENTION] IA du contenu non installee : la recherche se fera par mots-cles.
  pip install "faster-whisper>=1.0" || echo [ATTENTION] Transcription vocale non installee : les memos restent ecoutables.
  echo Telechargement des modeles d'IA (une seule fois)...
  python -m photomaster.download_models
)

REM ---------------------------------------------------------------- 5. redaction IA (facultatif)
echo.
echo [5/6] Redaction des comptes rendus par IA locale : facultatif, environ 2 Go.
echo       (Vous pouvez aussi utiliser Gemini plus tard, sans rien installer : Reglages ^> Ordinateur et IA.)
set /p RED="      Installer la redaction par IA locale ? [o/N] "
if /i "%RED%"=="o" (
  pip install -r requirements-redaction.txt || echo [ATTENTION] Redaction IA non installee : le reste fonctionne normalement.
)

REM ---------------------------------------------------------------- 6. raccourcis, inscription Windows
echo.
echo [6/6] Raccourcis et inscription dans la liste des programmes...
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0creer_raccourci.ps1"
set "KEY=HKCU\Software\Microsoft\Windows\CurrentVersion\Uninstall\PhotoMaster"
reg add "%KEY%" /v DisplayName /d "PhotoMaster" /f >nul
reg add "%KEY%" /v DisplayVersion /d "3.1.0" /f >nul
reg add "%KEY%" /v Publisher /d "didail84" /f >nul
reg add "%KEY%" /v InstallLocation /d "%~dp0." /f >nul
reg add "%KEY%" /v DisplayIcon /d "%~dp0photomaster\assets\icon.ico" /f >nul
reg add "%KEY%" /v UninstallString /d "\"%~dp0Desinstaller_Windows.bat\"" /f >nul
reg add "%KEY%" /v URLInfoAbout /d "https://github.com/didail84/photomaster" /f >nul
reg add "%KEY%" /v NoModify /t REG_DWORD /d 1 /f >nul
reg add "%KEY%" /v NoRepair /t REG_DWORD /d 1 /f >nul
python -m photomaster.install_info

echo.
echo ============================================================
echo   Installation terminee.
echo   Lancez PhotoMaster depuis le Bureau ou le menu Demarrer.
echo   Premier lancement conseille : Outils ^> Verifier mon installation.
echo   Desinstaller : Parametres ^> Applications, ou Desinstaller_Windows.bat
echo ============================================================
pause
