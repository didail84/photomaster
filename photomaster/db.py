"""Base de données SQLite de la bibliothèque."""
from __future__ import annotations

import sqlite3
import threading
import time
from pathlib import Path

import numpy as np

SCHEMA_VERSION = 4

SCHEMA = """
CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT);

CREATE TABLE IF NOT EXISTS folders (
    id INTEGER PRIMARY KEY,
    path TEXT UNIQUE NOT NULL,
    enabled INTEGER DEFAULT 1,
    last_scan REAL
);

CREATE TABLE IF NOT EXISTS photos (
    id INTEGER PRIMARY KEY,
    path TEXT UNIQUE NOT NULL,
    folder TEXT,
    filename TEXT,
    ext TEXT,
    size INTEGER,
    mtime REAL,
    md5 TEXT,
    width INTEGER,
    height INTEGER,
    taken_at TEXT,
    taken_ts REAL,
    date_source TEXT,
    camera_make TEXT,
    camera_model TEXT,
    lens TEXT,
    iso INTEGER,
    fnumber REAL,
    exposure TEXT,
    focal REAL,
    lat REAL,
    lon REAL,
    alt REAL,
    place_city TEXT,
    place_dept TEXT,
    place_region TEXT,
    place_country TEXT,
    place_poi TEXT,
    phash INTEGER,
    blur REAL,
    brightness REAL,
    overexposed REAL,
    quality_ok INTEGER DEFAULT 0,
    colors TEXT,
    color_hex TEXT,
    environment TEXT,
    description TEXT,
    favorite INTEGER DEFAULT 0,
    rating INTEGER DEFAULT 0,
    note TEXT,
    phase TEXT,
    chantier_id INTEGER,
    chantier_manual INTEGER DEFAULT 0,
    is_rejected INTEGER DEFAULT 0,
    rejected_reason TEXT,
    missing INTEGER DEFAULT 0,
    stage INTEGER DEFAULT 0,
    ai_sig TEXT,
    faces_done INTEGER DEFAULT 0,
    error TEXT,
    added_at REAL
);
CREATE INDEX IF NOT EXISTS ix_photos_ts ON photos(taken_ts);
CREATE INDEX IF NOT EXISTS ix_photos_md5 ON photos(md5);
CREATE INDEX IF NOT EXISTS ix_photos_chantier ON photos(chantier_id);
CREATE INDEX IF NOT EXISTS ix_photos_stage ON photos(stage);

CREATE TABLE IF NOT EXISTS embeddings (
    photo_id INTEGER PRIMARY KEY REFERENCES photos(id) ON DELETE CASCADE,
    clip BLOB,
    basic BLOB
);

CREATE TABLE IF NOT EXISTS tags (
    id INTEGER PRIMARY KEY,
    name TEXT UNIQUE NOT NULL,
    category TEXT
);

CREATE TABLE IF NOT EXISTS photo_tags (
    photo_id INTEGER REFERENCES photos(id) ON DELETE CASCADE,
    tag_id INTEGER REFERENCES tags(id) ON DELETE CASCADE,
    score REAL,
    source TEXT,              -- auto | manual | removed
    PRIMARY KEY (photo_id, tag_id)
);
CREATE INDEX IF NOT EXISTS ix_pt_tag ON photo_tags(tag_id);

CREATE TABLE IF NOT EXISTS persons (
    id INTEGER PRIMARY KEY,
    name TEXT,
    hidden INTEGER DEFAULT 0,
    centroid BLOB,
    cover_face_id INTEGER,
    created_at REAL
);

CREATE TABLE IF NOT EXISTS faces (
    id INTEGER PRIMARY KEY,
    photo_id INTEGER REFERENCES photos(id) ON DELETE CASCADE,
    x REAL, y REAL, w REAL, h REAL,
    score REAL,
    embedding BLOB,
    person_id INTEGER REFERENCES persons(id) ON DELETE SET NULL,
    locked INTEGER DEFAULT 0,
    ignored INTEGER DEFAULT 0,
    crop_path TEXT
);
CREATE INDEX IF NOT EXISTS ix_faces_photo ON faces(photo_id);
CREATE INDEX IF NOT EXISTS ix_faces_person ON faces(person_id);

CREATE TABLE IF NOT EXISTS albums (
    id INTEGER PRIMARY KEY,
    name TEXT UNIQUE NOT NULL,
    created_at REAL
);
CREATE TABLE IF NOT EXISTS album_photos (
    album_id INTEGER REFERENCES albums(id) ON DELETE CASCADE,
    photo_id INTEGER REFERENCES photos(id) ON DELETE CASCADE,
    added_at REAL,
    PRIMARY KEY (album_id, photo_id)
);

CREATE TABLE IF NOT EXISTS chantiers (
    id INTEGER PRIMARY KEY,
    name TEXT NOT NULL,
    client TEXT,
    address TEXT,
    city TEXT,
    lat REAL,
    lon REAL,
    radius_m REAL DEFAULT 300,
    start_date TEXT,
    end_date TEXT,
    ouvrage TEXT,
    materiaux TEXT,
    reference TEXT,
    description TEXT,
    status TEXT,
    folder TEXT,
    created_at REAL
);

CREATE TABLE IF NOT EXISTS lieux (
    id INTEGER PRIMARY KEY,
    name TEXT NOT NULL,
    lat REAL, lon REAL,
    radius_m REAL DEFAULT 2000
);
CREATE TABLE IF NOT EXISTS annotations (
    photo_id INTEGER PRIMARY KEY REFERENCES photos(id) ON DELETE CASCADE,
    shapes TEXT,
    updated_at REAL
);

CREATE TABLE IF NOT EXISTS plans (
    id INTEGER PRIMARY KEY,
    chantier_id INTEGER REFERENCES chantiers(id) ON DELETE CASCADE,
    name TEXT,
    path TEXT,
    width INTEGER,
    height INTEGER,
    created_at REAL
);
CREATE TABLE IF NOT EXISTS plan_pins (
    plan_id INTEGER REFERENCES plans(id) ON DELETE CASCADE,
    photo_id INTEGER REFERENCES photos(id) ON DELETE CASCADE,
    x REAL, y REAL,
    PRIMARY KEY (plan_id, photo_id)
);

CREATE TABLE IF NOT EXISTS reserves (
    id INTEGER PRIMARY KEY,
    chantier_id INTEGER REFERENCES chantiers(id) ON DELETE CASCADE,
    num INTEGER,
    title TEXT,
    description TEXT,
    location TEXT,
    responsable TEXT,
    status TEXT DEFAULT 'ouverte',
    created_date TEXT,
    due_date TEXT,
    lifted_date TEXT,
    plan_id INTEGER,
    x REAL, y REAL
);
CREATE TABLE IF NOT EXISTS reserve_photos (
    reserve_id INTEGER REFERENCES reserves(id) ON DELETE CASCADE,
    photo_id INTEGER REFERENCES photos(id) ON DELETE CASCADE,
    kind TEXT,                 -- constat | levee
    PRIMARY KEY (reserve_id, photo_id)
);

CREATE TABLE IF NOT EXISTS rules (
    id INTEGER PRIMARY KEY,
    name TEXT,
    filter_json TEXT,
    action TEXT,               -- album | tag | chantier | favorite | phase
    action_value TEXT,
    enabled INTEGER DEFAULT 1,
    last_run REAL,
    last_count INTEGER
);

CREATE TABLE IF NOT EXISTS weather (
    lat_r REAL, lon_r REAL, day TEXT,
    data TEXT,
    fetched_at REAL,
    PRIMARY KEY (lat_r, lon_r, day)
);

CREATE TABLE IF NOT EXISTS journal (
    chantier_id INTEGER REFERENCES chantiers(id) ON DELETE CASCADE,
    day TEXT,
    notes TEXT,
    effectif TEXT,
    engins TEXT,
    livraisons TEXT,
    intemperie INTEGER DEFAULT 0,
    heures_perdues REAL,
    PRIMARY KEY (chantier_id, day)
);

CREATE TABLE IF NOT EXISTS checklist_items (
    id INTEGER PRIMARY KEY,
    chantier_id INTEGER REFERENCES chantiers(id) ON DELETE CASCADE,
    position INTEGER,
    title TEXT,
    phase TEXT,
    tag TEXT,
    hint TEXT,
    required INTEGER DEFAULT 1
);
CREATE TABLE IF NOT EXISTS checklist_photos (
    item_id INTEGER REFERENCES checklist_items(id) ON DELETE CASCADE,
    photo_id INTEGER REFERENCES photos(id) ON DELETE CASCADE,
    PRIMARY KEY (item_id, photo_id)
);

CREATE TABLE IF NOT EXISTS voice_notes (
    id INTEGER PRIMARY KEY,
    photo_id INTEGER REFERENCES photos(id) ON DELETE SET NULL,
    chantier_id INTEGER REFERENCES chantiers(id) ON DELETE SET NULL,
    path TEXT,
    source_file TEXT,
    duration REAL,
    recorded_at REAL,
    transcript TEXT,
    created_at REAL
);

CREATE TABLE IF NOT EXISTS edits (
    photo_id INTEGER PRIMARY KEY REFERENCES photos(id) ON DELETE CASCADE,
    ops TEXT,
    path TEXT,
    updated_at REAL
);

CREATE TABLE IF NOT EXISTS species (
    id INTEGER PRIMARY KEY,
    latin TEXT UNIQUE NOT NULL,
    nom TEXT,
    famille TEXT,
    categorie TEXT,            -- hélophyte | aquatique | arbre | arbuste | herbacée | …
    invasive INTEGER DEFAULT 0,
    source TEXT                -- base | herbier | manuel
);
CREATE TABLE IF NOT EXISTS photo_species (
    photo_id INTEGER REFERENCES photos(id) ON DELETE CASCADE,
    species_id INTEGER REFERENCES species(id) ON DELETE CASCADE,
    PRIMARY KEY (photo_id, species_id)
);
CREATE TABLE IF NOT EXISTS pointage (
    id INTEGER PRIMARY KEY,
    chantier_id INTEGER REFERENCES chantiers(id) ON DELETE CASCADE,
    day TEXT,
    salarie TEXT,
    heures REAL,
    activite TEXT,
    import_key TEXT UNIQUE,
    imported_at REAL
);

CREATE TABLE IF NOT EXISTS saved_searches (
    id INTEGER PRIMARY KEY,
    name TEXT UNIQUE,
    filter_json TEXT,
    created_at REAL
);
"""

# colonnes ajoutées après la v1 : (table, colonne, déclaration)
MIGRATIONS = [
    ("photos", "media_type", "TEXT DEFAULT 'photo'"),
    ("photos", "duration", "REAL"),
    ("photos", "is_drone", "INTEGER DEFAULT 0"),
    ("photos", "rel_alt", "REAL"),
    ("photos", "gimbal_pitch", "REAL"),
    ("photos", "geo_source", "TEXT"),
    ("photos", "ocr_text", "TEXT"),
    ("photos", "ocr_done", "INTEGER DEFAULT 0"),
    ("photos", "quality_score", "REAL"),
    ("photos", "eyes_closed", "INTEGER DEFAULT 0"),
    ("photos", "reviewed", "INTEGER DEFAULT 1"),
    ("photos", "repere", "TEXT"),
    ("photos", "xmp_written", "REAL"),
    ("photos", "xmp_read", "INTEGER DEFAULT 0"),
    ("chantiers", "maitre_ouvrage", "TEXT"),
    ("chantiers", "maitre_oeuvre", "TEXT"),
    ("chantiers", "montant", "TEXT"),
    ("chantiers", "reception_date", "TEXT"),
    ("chantiers", "in_book", "INTEGER DEFAULT 1"),
    # v3
    ("photos", "source", "TEXT"),
    ("photos", "software", "TEXT"),
    ("photos", "copy_of", "INTEGER"),
    ("photos", "copy_checked", "INTEGER DEFAULT 0"),
    ("photos", "is_pano", "INTEGER DEFAULT 0"),
    ("photos", "integrity", "TEXT"),
    ("chantiers", "checklist_template", "TEXT"),
    # v3.1
    ("photos", "private", "INTEGER DEFAULT 0"),
    ("photos", "recovered_from", "TEXT"),
]

POST_MIGRATION = """
CREATE INDEX IF NOT EXISTS ix_photos_media ON photos(media_type);
CREATE INDEX IF NOT EXISTS ix_photos_reviewed ON photos(reviewed);
CREATE INDEX IF NOT EXISTS ix_reserves_chantier ON reserves(chantier_id);
CREATE INDEX IF NOT EXISTS ix_photos_source ON photos(source);
CREATE INDEX IF NOT EXISTS ix_photos_copy ON photos(copy_of);
CREATE INDEX IF NOT EXISTS ix_voice_photo ON voice_notes(photo_id);
CREATE INDEX IF NOT EXISTS ix_species_photo ON photo_species(species_id);
CREATE INDEX IF NOT EXISTS ix_pointage_ch ON pointage(chantier_id, day);
"""


def to_blob(arr) -> bytes | None:
    if arr is None:
        return None
    return np.asarray(arr, dtype=np.float32).tobytes()


def from_blob(b) -> np.ndarray | None:
    if b is None:
        return None
    return np.frombuffer(b, dtype=np.float32)


class Database:
    """Une connexion par thread (SQLite en mode WAL)."""

    def __init__(self, path: Path, read_only: bool = False, shared: bool = False):
        self.path = Path(path)
        self.read_only = read_only
        self.shared = shared          # bibliothèque sur NAS : pas de mode WAL (incompatible avec les partages réseau)
        self._local = threading.local()
        self._lock = threading.RLock()
        con = self.conn
        if read_only:
            return
        con.executescript(SCHEMA)
        self._migrate(con)
        con.executescript(POST_MIGRATION)
        con.execute("INSERT OR REPLACE INTO meta(key, value) VALUES('schema', ?)", (str(SCHEMA_VERSION),))
        con.commit()

    @staticmethod
    def _migrate(con):
        """Ajoute les colonnes manquantes (bases créées avec une version précédente)."""
        cols = {}
        for table, col, decl in MIGRATIONS:
            if table not in cols:
                cols[table] = {r[1] for r in con.execute(f"PRAGMA table_info({table})")}
            if col not in cols[table]:
                con.execute(f"ALTER TABLE {table} ADD COLUMN {col} {decl}")
                cols[table].add(col)

    @property
    def conn(self) -> sqlite3.Connection:
        c = getattr(self._local, "conn", None)
        if c is None:
            if self.read_only:
                c = sqlite3.connect(f"{self.path.as_uri()}?mode=ro", uri=True, timeout=30, check_same_thread=False)
            else:
                c = sqlite3.connect(str(self.path), timeout=30, check_same_thread=False)
            c.row_factory = sqlite3.Row
            if not self.read_only:
                c.execute("PRAGMA journal_mode=" + ("DELETE" if self.shared else "WAL"))
            c.execute("PRAGMA synchronous=NORMAL")
            c.execute("PRAGMA foreign_keys=ON")
            self._local.conn = c
        return c

    def close(self):
        c = getattr(self._local, "conn", None)
        if c is not None:
            c.close()
            self._local.conn = None

    # --- raccourcis ----------------------------------------------------------
    def q(self, sql: str, params=()) -> list[sqlite3.Row]:
        return self.conn.execute(sql, params).fetchall()

    def q1(self, sql: str, params=()):
        return self.conn.execute(sql, params).fetchone()

    def scalar(self, sql: str, params=(), default=None):
        r = self.conn.execute(sql, params).fetchone()
        return r[0] if r and r[0] is not None else default

    def x(self, sql: str, params=(), commit=True) -> sqlite3.Cursor:
        with self._lock:
            cur = self.conn.execute(sql, params)
            if commit:
                self.conn.commit()
            return cur

    def xm(self, sql: str, seq, commit=True):
        with self._lock:
            self.conn.executemany(sql, seq)
            if commit:
                self.conn.commit()

    def commit(self):
        self.conn.commit()

    # --- photos ----------------------------------------------------------------
    def photo(self, pid: int):
        return self.q1("SELECT * FROM photos WHERE id=?", (pid,))

    def update_photo(self, pid: int, commit=True, **fields):
        if not fields:
            return
        cols = ", ".join(f"{k}=?" for k in fields)
        self.x(f"UPDATE photos SET {cols} WHERE id=?", (*fields.values(), pid), commit=commit)

    def set_many(self, ids, commit=True, **fields):
        cols = ", ".join(f"{k}=?" for k in fields)
        self.xm(f"UPDATE photos SET {cols} WHERE id=?", [(*fields.values(), i) for i in ids], commit=commit)

    # --- étiquettes ------------------------------------------------------------
    def tag_id(self, name: str, category: str | None = None) -> int:
        r = self.q1("SELECT id FROM tags WHERE name=?", (name,))
        if r:
            if category is not None:
                self.x("UPDATE tags SET category=? WHERE id=? AND (category IS NULL OR category<>?)",
                       (category, r[0], category), commit=False)
            return r[0]
        return self.x("INSERT INTO tags(name, category) VALUES(?,?)", (name, category)).lastrowid

    def photo_tags(self, pid: int) -> list[sqlite3.Row]:
        return self.q("""SELECT t.id, t.name, t.category, pt.score, pt.source FROM photo_tags pt
                         JOIN tags t ON t.id=pt.tag_id WHERE pt.photo_id=? AND pt.source<>'removed'
                         ORDER BY pt.source DESC, pt.score DESC""", (pid,))

    def add_manual_tag(self, pids, name: str, category: str | None = None):
        tid = self.tag_id(name, category)
        self.xm("INSERT OR REPLACE INTO photo_tags(photo_id, tag_id, score, source) VALUES(?,?,1.0,'manual')",
                [(p, tid) for p in pids])

    def remove_tag(self, pids, tag_id: int):
        # 'removed' empêche l'IA de remettre l'étiquette
        self.xm("INSERT OR REPLACE INTO photo_tags(photo_id, tag_id, score, source) VALUES(?,?,0,'removed')",
                [(p, tag_id) for p in pids])

    # --- embeddings --------------------------------------------------------------
    def set_embedding(self, pid: int, clip=None, basic=None, commit=True):
        row = self.q1("SELECT photo_id FROM embeddings WHERE photo_id=?", (pid,))
        if row is None:
            self.x("INSERT INTO embeddings(photo_id, clip, basic) VALUES(?,?,?)",
                   (pid, to_blob(clip), to_blob(basic)), commit=commit)
        else:
            if clip is not None:
                self.x("UPDATE embeddings SET clip=? WHERE photo_id=?", (to_blob(clip), pid), commit=commit)
            if basic is not None:
                self.x("UPDATE embeddings SET basic=? WHERE photo_id=?", (to_blob(basic), pid), commit=commit)

    def load_matrix(self, column: str, ids: list[int] | None = None):
        """Renvoie (ids, matrice N×D) pour la colonne 'clip' ou 'basic'."""
        assert column in ("clip", "basic")
        sql = f"""SELECT e.photo_id, e.{column} FROM embeddings e JOIN photos p ON p.id=e.photo_id
                  WHERE e.{column} IS NOT NULL AND p.missing=0"""
        rows = self.q(sql)
        if ids is not None:
            keep = set(ids)
            rows = [r for r in rows if r[0] in keep]
        if not rows:
            return [], np.zeros((0, 0), dtype=np.float32)
        out_ids = [r[0] for r in rows]
        mat = np.vstack([np.frombuffer(r[1], dtype=np.float32) for r in rows])
        return out_ids, mat

    # --- divers ----------------------------------------------------------------
    def now(self) -> float:
        return time.time()
