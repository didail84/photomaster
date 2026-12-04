"""Puissance de l'ordinateur et mode « IA légère ».

Sur un ordinateur ancien ou peu doté en mémoire (ex. MacBook Pro 2011, 4 à 8 Go),
PhotoMaster utilise des modèles plus petits et moins de calculs en parallèle :

    • transcription vocale : modèle Whisper « base » (≈ 145 Mo) au lieu de « small » (≈ 470 Mo) ;
    • rédaction IA : Qwen2.5-1.5B (≈ 1 Go) au lieu de Qwen2.5-3B (≈ 2 Go), contexte réduit ;
    • analyse des photos : 2 calculs en parallèle au lieu de 4.

Réglage « performance » : auto (défaut) | normal | leger.
"""
from __future__ import annotations

import os
import platform
import sys


def ram_gb() -> float | None:
    try:
        if sys.platform == "win32":
            import ctypes

            class MEMORYSTATUSEX(ctypes.Structure):
                _fields_ = [("dwLength", ctypes.c_ulong), ("dwMemoryLoad", ctypes.c_ulong),
                            ("ullTotalPhys", ctypes.c_ulonglong), ("ullAvailPhys", ctypes.c_ulonglong),
                            ("ullTotalPageFile", ctypes.c_ulonglong), ("ullAvailPageFile", ctypes.c_ulonglong),
                            ("ullTotalVirtual", ctypes.c_ulonglong), ("ullAvailVirtual", ctypes.c_ulonglong),
                            ("sullAvailExtendedVirtual", ctypes.c_ulonglong)]
            st = MEMORYSTATUSEX()
            st.dwLength = ctypes.sizeof(MEMORYSTATUSEX)
            ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(st))
            return st.ullTotalPhys / 1024 ** 3
        return os.sysconf("SC_PAGE_SIZE") * os.sysconf("SC_PHYS_PAGES") / 1024 ** 3
    except Exception:
        return None


def machine() -> dict:
    mac_ver = platform.mac_ver()[0] if sys.platform == "darwin" else ""
    return {
        "systeme": {"win32": "Windows", "darwin": "macOS"}.get(sys.platform, "Linux"),
        "version": mac_ver or platform.release(),
        "processeur": platform.machine(),
        "coeurs": os.cpu_count() or 1,
        "ram_go": ram_gb(),
        "python": platform.python_version(),
    }


def auto_light(info: dict | None = None) -> tuple[bool, str]:
    """Faut-il le mode léger ? Renvoie (oui/non, raison)."""
    info = info or machine()
    ram = info.get("ram_go")
    if ram is not None and ram < 7.5:
        return True, f"{ram:.0f} Go de mémoire"
    if info.get("coeurs", 4) <= 2:
        return True, f"{info['coeurs']} cœurs"
    if info.get("systeme") == "macOS" and info.get("processeur") == "x86_64":
        try:
            major = int((info.get("version") or "0").split(".")[0])
        except ValueError:
            major = 0
        if major and major <= 12:
            return True, "Mac Intel ancien (macOS 12 ou avant)"
    return False, ""


def is_light(app_settings=None) -> bool:
    mode = (app_settings.get("performance", "auto") if app_settings is not None else "auto") or "auto"
    if mode == "leger":
        return True
    if mode == "normal":
        return False
    return auto_light()[0]


def analysis_workers(app_settings=None) -> int:
    n = max(1, min(4, os.cpu_count() or 2))
    return min(n, 2) if is_light(app_settings) else n


def whisper_model(app_settings=None) -> str:
    return "base" if is_light(app_settings) else "small"


def llm_choice(app_settings=None) -> tuple[str, str, int]:
    """(dépôt, fichier, taille du contexte) du modèle de rédaction."""
    if is_light(app_settings):
        return "Qwen/Qwen2.5-1.5B-Instruct-GGUF", "qwen2.5-1.5b-instruct-q4_k_m.gguf", 2048
    return "Qwen/Qwen2.5-3B-Instruct-GGUF", "qwen2.5-3b-instruct-q4_k_m.gguf", 4096
