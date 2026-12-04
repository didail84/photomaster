"""Fiche d'installation lue par Relais et Grand Ménage (écrite par les scripts d'installation).

    python -m photomaster.install_info            → écrit installation.json (données + dossier du programme)
    python -m photomaster.install_info --effacer  → la retire (désinstallation)
"""
from __future__ import annotations

import json
import sys
import time
from pathlib import Path

from . import APP_ID, APP_NAME, APP_PUBLISHER, APP_REPO, APP_VERSION
from .config import app_data_dir

FILE = "installation.json"


def info(prog_dir: Path) -> dict:
    plat = {"win32": "windows", "darwin": "mac"}.get(sys.platform, "linux")
    launch = {"windows": "lancer_windows.bat", "mac": "lancer_mac.command", "linux": "lancer_linux.sh"}[plat]
    unin = {"windows": "Desinstaller_Windows.bat", "mac": "Desinstaller_Mac.command",
            "linux": "desinstaller_linux.sh"}[plat]
    out = {"nom": APP_NAME, "id": APP_ID, "editeur": APP_PUBLISHER, "depot": APP_REPO, "version": APP_VERSION,
           "plateforme": plat, "installe_le": time.strftime("%Y-%m-%dT%H:%M:%S"),
           "dossier_programme": str(prog_dir), "lanceur": str(prog_dir / launch),
           "desinstalleur": str(prog_dir / unin), "donnees": str(app_data_dir()),
           "environnement_python": str(prog_dir / ".venv")}
    if plat == "mac":
        out["application"] = str(Path.home() / "Applications" / f"{APP_NAME}.app")
    if plat == "windows":
        out["raccourcis"] = ["%USERPROFILE%\\Desktop\\PhotoMaster.lnk",
                             "%APPDATA%\\Microsoft\\Windows\\Start Menu\\Programs\\PhotoMaster.lnk"]
        out["registre"] = "HKCU\\Software\\Microsoft\\Windows\\CurrentVersion\\Uninstall\\PhotoMaster"
    if plat == "linux":
        out["raccourcis"] = [str(Path.home() / ".local/share/applications/photomaster.desktop")]
    return out


def write(prog_dir: Path | None = None) -> dict:
    prog_dir = Path(prog_dir or Path(__file__).resolve().parents[1])
    data = info(prog_dir)
    txt = json.dumps(data, ensure_ascii=False, indent=2)
    (app_data_dir() / FILE).write_text(txt, encoding="utf-8")
    (prog_dir / FILE).write_text(txt, encoding="utf-8")
    return data


def erase(prog_dir: Path | None = None):
    prog_dir = Path(prog_dir or Path(__file__).resolve().parents[1])
    for p in (app_data_dir() / FILE, prog_dir / FILE):
        try:
            p.unlink()
        except OSError:
            pass


if __name__ == "__main__":
    if "--effacer" in sys.argv:
        erase()
    else:
        d = write()
        print(f"Fiche d'installation écrite : {d['donnees']}/{FILE}")
