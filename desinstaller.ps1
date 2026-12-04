# Désinstallation de PhotoMaster (Windows) — lancé par Desinstaller_Windows.bat
# Les photos ne sont jamais touchées. Tout ce qui est retiré part à la Corbeille
# (sauf l'environnement Python .venv, effacé directement car très volumineux et recréable).
param([string]$Dossier, [switch]$Tout, [switch]$GarderDonnees)
$ErrorActionPreference = "Continue"
try { [Console]::OutputEncoding = [Text.Encoding]::UTF8 } catch {}
$Host.UI.RawUI.WindowTitle = "Désinstallation de PhotoMaster"
Write-Host "============================================================"
Write-Host "  Désinstallation de PhotoMaster"
Write-Host "============================================================"

function Fin($code) { Write-Host ""; Read-Host "Entrée pour fermer" | Out-Null; exit $code }

try { $Dossier = (Resolve-Path $Dossier).Path } catch { Write-Host "Dossier introuvable : $Dossier"; Fin 1 }
# garde-fou : on ne touche qu'à un vrai dossier PhotoMaster
if (-not (Test-Path (Join-Path $Dossier "main.py")) -or -not (Test-Path (Join-Path $Dossier "photomaster\__init__.py"))) {
    Write-Host "Ce dossier ne ressemble pas à PhotoMaster : rien n'est fait."
    Write-Host $Dossier
    Fin 1
}
$Donnees = Join-Path $env:APPDATA "PhotoMaster"
Write-Host "Programme : $Dossier"
Write-Host "Données   : $Donnees"
Write-Host "Vos photos ne sont pas touchées."
Write-Host ""

if (-not $Tout -and -not $GarderDonnees) {
    $r = Read-Host "Garder vos données PhotoMaster (étiquettes, visages, chantiers, journal) pour une réinstallation ? [O/n]"
    if ($r -match '^[nN]') { $Tout = $true }
    $ok = Read-Host "Confirmer la désinstallation de PhotoMaster ? [o/N]"
    if ($ok -notmatch '^[oOyY]') { Write-Host "Annulé : rien n'a été modifié."; Fin 0 }
}

# 1. fermer PhotoMaster s'il est ouvert
Write-Host "[1/5] Fermeture de PhotoMaster…"
Start-Sleep -Seconds 1
Get-CimInstance Win32_Process -ErrorAction SilentlyContinue |
    Where-Object { $_.Name -like "python*" -and $_.CommandLine -like "*$Dossier*main.py*" } |
    ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }
Start-Sleep -Seconds 1

Add-Type -AssemblyName Microsoft.VisualBasic
$script:Echecs = 0
function Corbeille($p) {
    if (Test-Path -LiteralPath $p) {
        try {
            if ((Get-Item -LiteralPath $p).PSIsContainer) {
                [Microsoft.VisualBasic.FileIO.FileSystem]::DeleteDirectory($p, 'OnlyErrorDialogs', 'SendToRecycleBin')
            } else {
                [Microsoft.VisualBasic.FileIO.FileSystem]::DeleteFile($p, 'OnlyErrorDialogs', 'SendToRecycleBin')
            }
        } catch { Write-Host "   (impossible de mettre à la corbeille : $p)"; $script:Echecs++ }
    }
}

# 2. raccourcis
Write-Host "[2/5] Raccourcis du Bureau et du menu Démarrer…"
foreach ($k in @("Desktop", "Programs")) {
    $d = [Environment]::GetFolderPath($k)
    if ($d) { Remove-Item (Join-Path $d "PhotoMaster.lnk") -ErrorAction SilentlyContinue }
}

# 3. inscription dans « Applications et fonctionnalités »
Write-Host "[3/5] Liste des programmes de Windows…"
Remove-Item "HKCU:\Software\Microsoft\Windows\CurrentVersion\Uninstall\PhotoMaster" -Recurse -ErrorAction SilentlyContinue

# 4. données
if ($Tout -and (Test-Path -LiteralPath $Donnees)) {
    Write-Host "[4/5] Sauvegarde puis mise à la corbeille des données…"
    $zip = Join-Path ([Environment]::GetFolderPath("MyDocuments")) ("PhotoMaster - sauvegarde " + (Get-Date -Format "yyyy-MM-dd HH'h'mm") + ".zip")
    try {
        Add-Type -AssemblyName System.IO.Compression.FileSystem
        $z = [System.IO.Compression.ZipFile]::Open($zip, 'Create')
        Get-ChildItem -LiteralPath $Donnees -Recurse -File |
            Where-Object { $_.FullName -notmatch '\\(thumbnails|faces|cache|models)\\' } |
            ForEach-Object {
                $rel = $_.FullName.Substring($Donnees.Length + 1)
                [System.IO.Compression.ZipFileExtensions]::CreateEntryFromFile($z, $_.FullName, "PhotoMaster\" + $rel) | Out-Null
            }
        $z.Dispose()
        Write-Host "   Sauvegarde : $zip"
        Corbeille $Donnees
    } catch {
        Write-Host "   Sauvegarde impossible ($_) : les données sont GARDÉES par sécurité."
    }
} else {
    Write-Host "[4/5] Données gardées : $Donnees"
    Remove-Item (Join-Path $Donnees "installation.json") -ErrorAction SilentlyContinue
}

# 5. programme
Write-Host "[5/5] Programme…"
Remove-Item -LiteralPath (Join-Path $Dossier ".venv") -Recurse -Force -ErrorAction SilentlyContinue
Corbeille $Dossier

Write-Host ""
Write-Host "============================================================"
if ($script:Echecs -gt 0) {
    Write-Host "  Désinstallation incomplète : $($script:Echecs) élément(s) n'ont pas pu être retirés (voir ci-dessus)."
    Write-Host "  Fermez PhotoMaster et l'Explorateur sur ces dossiers, puis relancez la désinstallation."
} else {
    Write-Host "  PhotoMaster est désinstallé."
    if (-not $Tout) { Write-Host "  Vos données sont gardées : une réinstallation les retrouvera." }
    Write-Host "  Tout est dans la Corbeille tant que vous ne la videz pas."
}
Write-Host "============================================================"
Fin 0
