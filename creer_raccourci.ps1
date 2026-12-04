# Crée le raccourci PhotoMaster sur le Bureau (appelé par Installer_Windows.bat)
$dir = Split-Path -Parent $MyInvocation.MyCommand.Path
$ws = New-Object -ComObject WScript.Shell
$lnk = $ws.CreateShortcut([Environment]::GetFolderPath("Desktop") + "\PhotoMaster.lnk")
$lnk.TargetPath = Join-Path $dir ".venv\Scripts\pythonw.exe"
$lnk.Arguments = '"' + (Join-Path $dir "main.py") + '"'
$lnk.WorkingDirectory = $dir
$lnk.IconLocation = Join-Path $dir "photomaster\assets\icon.ico"
$lnk.Description = "PhotoMaster - photothèque intelligente"
$lnk.Save()
# même raccourci dans le menu Démarrer
$menu = Join-Path ([Environment]::GetFolderPath("Programs")) "PhotoMaster.lnk"
$m = $ws.CreateShortcut($menu)
$m.TargetPath = $lnk.TargetPath
$m.Arguments = $lnk.Arguments
$m.WorkingDirectory = $dir
$m.IconLocation = $lnk.IconLocation
$m.Description = $lnk.Description
$m.Save()
Write-Host "Raccourcis créés sur le Bureau et dans le menu Démarrer."
