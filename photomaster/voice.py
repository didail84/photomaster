"""Notes vocales : mémos du téléphone (m4a, mp3, wav, opus WhatsApp…) ou enregistrés au micro,
rattachés à une photo et à un chantier, puis transcrits en texte sur l'ordinateur (Whisper, hors ligne).

Le texte transcrit est cherchable comme les notes écrites et repris dans le journal de chantier.
"""
from __future__ import annotations

import shutil
import threading
import time
from datetime import datetime
from pathlib import Path

from .config import models_dir
from .imaging import date_from_filename

AUDIO_EXT = {".m4a", ".mp3", ".wav", ".ogg", ".opus", ".aac", ".flac", ".amr", ".3gp", ".caf", ".webm"}
WHISPER_MODEL = "small"          # ≈ 460 Mo ; « base » en mode IA légère (voir perf.py)


class Transcriber:
    _inst = None
    _lock = threading.Lock()

    def __init__(self):
        self.model = None
        self.error = None
        self.backend = None      # remplaçable (tests) : objet avec .transcribe(path) -> str

    @classmethod
    def get(cls) -> "Transcriber":
        with cls._lock:
            if cls._inst is None:
                cls._inst = Transcriber()
            return cls._inst

    @staticmethod
    def installed() -> bool:
        import importlib.util
        return importlib.util.find_spec("faster_whisper") is not None

    def available(self) -> bool:
        return self.backend is not None or self.installed()

    def load(self) -> bool:
        if self.backend is not None or self.model is not None:
            return True
        try:
            from faster_whisper import WhisperModel  # type: ignore
            from . import perf
            from .config import AppSettings
            self.model_name = perf.whisper_model(AppSettings())
            self.model = WhisperModel(self.model_name, device="cpu", compute_type="int8",
                                      download_root=str(models_dir() / "whisper"))
            return True
        except Exception as e:
            self.error = f"{type(e).__name__}: {e}"
            return False

    def transcribe(self, path: str) -> str:
        if self.backend is not None:
            return self.backend.transcribe(path)
        if not self.load():
            raise RuntimeError(self.error or "Transcription indisponible")
        segments, _ = self.model.transcribe(str(path), language="fr", vad_filter=True, beam_size=1)
        return " ".join(s.text.strip() for s in segments).strip()


def audio_duration(path: str) -> float | None:
    try:
        import av  # type: ignore
        with av.open(str(path)) as c:
            if c.duration:
                return c.duration / 1_000_000
    except Exception:
        pass
    try:
        import wave
        with wave.open(str(path)) as w:
            return w.getnframes() / float(w.getframerate())
    except Exception:
        return None


def recorded_time(path: Path) -> float:
    d = date_from_filename(path.name)
    if d and (d.hour or d.minute):
        return d.timestamp()
    st = path.stat()
    t = min(st.st_mtime, getattr(st, "st_birthtime", st.st_mtime))
    if d:       # nom avec seulement la date (WhatsApp PTT-AAAAMMJJ) : on garde l'heure du fichier si le jour concorde
        if datetime.fromtimestamp(t).date() == d.date():
            return t
        return d.timestamp() + 12 * 3600
    return t


def voice_path(lib, vid: int, ext: str) -> Path:
    p = Path(lib.dir) / "voice" / f"{vid}{ext}"
    p.parent.mkdir(parents=True, exist_ok=True)
    return p


def attach(lib, file: str, photo_id: int | None = None, chantier_id: int | None = None,
           when: float | None = None) -> int:
    """Copie le fichier audio dans la bibliothèque et le rattache (photo / chantier)."""
    db = lib.db
    src = Path(file)
    when = when or recorded_time(src)
    if photo_id and not chantier_id:
        chantier_id = db.scalar("SELECT chantier_id FROM photos WHERE id=?", (photo_id,))
    vid = db.x("""INSERT INTO voice_notes(photo_id, chantier_id, source_file, duration, recorded_at, created_at)
                  VALUES(?,?,?,?,?,?)""", (photo_id, chantier_id, str(src), audio_duration(str(src)), when,
                                            time.time())).lastrowid
    dest = voice_path(lib, vid, src.suffix.lower())
    shutil.copy2(src, dest)
    db.x("UPDATE voice_notes SET path=? WHERE id=?", (str(dest), vid))
    return vid


def match_photo(lib, when: float, minutes: float = 10) -> tuple[int | None, int | None]:
    """Photo prise au plus près de l'enregistrement (± minutes), et son chantier."""
    r = lib.db.q1("""SELECT id, chantier_id, ABS(taken_ts - ?) d FROM photos WHERE taken_ts IS NOT NULL AND missing=0
                     AND date_source<>'fichier' AND ABS(taken_ts - ?) <= ? ORDER BY d LIMIT 1""",
                  (when, when, minutes * 60))
    if r:
        return r["id"], r["chantier_id"]
    day = datetime.fromtimestamp(when).strftime("%Y-%m-%d")
    c = lib.db.q1("""SELECT chantier_id, COUNT(*) n FROM photos WHERE substr(taken_at,1,10)=? AND chantier_id IS NOT NULL
                     GROUP BY chantier_id ORDER BY n DESC LIMIT 1""", (day,))
    return None, (c[0] if c else None)


def import_files(lib, files, minutes: float = 10) -> dict:
    """Importe des mémos vocaux et les rattache automatiquement d'après l'heure d'enregistrement."""
    out = {"imported": 0, "linked_photo": 0, "linked_chantier": 0}
    known = {r[0] for r in lib.db.q("SELECT source_file FROM voice_notes")}
    for f in files:
        p = Path(f)
        if p.suffix.lower() not in AUDIO_EXT or str(p) in known:
            continue
        when = recorded_time(p)
        pid, cid = match_photo(lib, when, minutes)
        attach(lib, str(p), pid, cid, when)
        out["imported"] += 1
        out["linked_photo"] += 1 if pid else 0
        out["linked_chantier"] += 1 if cid else 0
    return out


def import_folder(lib, folder: str, minutes: float = 10) -> dict:
    files = [str(p) for p in Path(folder).rglob("*") if p.suffix.lower() in AUDIO_EXT]
    return import_files(lib, files, minutes)


def transcribe_pending(lib, progress=lambda *a: None, cancel=lambda: False) -> int:
    tr = Transcriber.get()
    if not tr.available():
        return 0
    rows = lib.db.q("SELECT id, path FROM voice_notes WHERE transcript IS NULL AND path IS NOT NULL ORDER BY id")
    if rows:
        progress("Chargement du modèle de transcription (1re fois : téléchargement ≈ 460 Mo)", 0, len(rows))
    done = 0
    for i, r in enumerate(rows):
        if cancel():
            break
        try:
            txt = tr.transcribe(r["path"])
        except Exception:
            if tr.error:
                break
            txt = ""
        lib.db.x("UPDATE voice_notes SET transcript=? WHERE id=?", (txt, r["id"]))
        done += 1
        progress("Transcription des notes vocales", i + 1, len(rows))
    return done


def for_photo(lib, pid):
    return lib.db.q("SELECT * FROM voice_notes WHERE photo_id=? ORDER BY recorded_at", (pid,))


def for_chantier(lib, cid):
    return lib.db.q("SELECT * FROM voice_notes WHERE chantier_id=? ORDER BY recorded_at", (cid,))


def delete(lib, vid):
    r = lib.db.q1("SELECT path FROM voice_notes WHERE id=?", (vid,))
    lib.db.x("DELETE FROM voice_notes WHERE id=?", (vid,))
    if r and r[0]:
        try:
            Path(r[0]).unlink()
        except OSError:
            pass
