"""Réception Wi-Fi : envoyer les photos du téléphone vers PhotoMaster sans passer par WhatsApp.

PhotoMaster ouvre une petite page web sur le réseau local (ex. http://192.168.1.20:8765/?k=ab12cd).
Le téléphone l'ouvre dans Safari ou Chrome (fonctionne avec les anciens iPhone : simple page web),
choisit des photos et vidéos, et les envoie. Les fichiers arrivent tels quels (date d'origine, appareil),
dans « <bibliothèque>/Reçues par Wi-Fi/AAAA-MM-JJ/ », dossier ajouté aux dossiers surveillés.

Sécurité : seul un téléphone qui connaît le code de la page (k=…) peut envoyer ; rien ne peut être lu
ou téléchargé depuis l'ordinateur ; le service s'arrête quand on ferme la fenêtre de réception.
"""
from __future__ import annotations

import hashlib
import html
import os
import re
import secrets
import socket
import threading
import time
import urllib.parse
from datetime import date
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from .config import ALL_EXTENSIONS

FOLDER_NAME = "Reçues par Wi-Fi"
MAX_SIZE = 8 * 1024 ** 3          # 8 Go par fichier (vidéos)


def local_ip() -> str | None:
    """Adresse de l'ordinateur sur le réseau local (aucune donnée n'est envoyée)."""
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect(("10.255.255.255", 1))
        ip = s.getsockname()[0]
    except OSError:
        ip = None
    finally:
        s.close()
    if not ip or ip.startswith("127."):
        try:
            ip = socket.gethostbyname(socket.gethostname())
        except OSError:
            ip = None
    return None if (not ip or ip.startswith("127.")) else ip


def safe_name(name: str) -> str:
    name = os.path.basename(name.replace("\\", "/")).strip() or "photo.jpg"
    name = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", name)
    return name[:150]


PAGE = """<!doctype html><html lang="fr"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Envoyer vers PhotoMaster</title>
<style>
body{font-family:-apple-system,Helvetica,Arial,sans-serif;margin:0;background:#f3f5f3;color:#17201b}
.w{max-width:560px;margin:0 auto;padding:18px}
h1{font-size:24px;margin:8px 0 4px}p{color:#56635b;line-height:1.45}
label.b{display:block;text-align:center;background:#2e7d5b;color:#fff;font-size:20px;font-weight:bold;
 padding:22px;border-radius:12px;margin:18px 0}
input{display:none}#l{list-style:none;padding:0;margin:0}
#l li{background:#fff;border:1px solid #d5ddd7;border-radius:8px;padding:10px;margin:6px 0;font-size:15px;
 word-wrap:break-word}
.bar{height:6px;background:#e1efe7;border-radius:3px;margin-top:6px;overflow:hidden}
.bar i{display:block;height:6px;width:0;background:#2e7d5b}
.ok{color:#2e7d5b;font-weight:bold}.er{color:#b45309;font-weight:bold}
#t{font-size:18px;font-weight:bold;margin:12px 0}small{color:#56635b}
</style></head><body><div class="w">
<h1>📷 PhotoMaster</h1>
<p>Bibliothèque : <b>%(lib)s</b> sur <b>%(host)s</b></p>
<label class="b" for="f">Choisir des photos ou vidéos</label>
<input id="f" type="file" multiple accept="image/*,video/*">
<div id="t"></div><ul id="l"></ul>
<p><small>Les fichiers sont envoyés tels quels, avec leur date d'origine. Laissez cette page ouverte
pendant l'envoi. Selon la version de l'iPhone, la position GPS peut être retirée par le téléphone :
PhotoMaster la retrouve si la même photo arrive aussi par une autre voie.</small></p>
</div>
<script>
var K=%(key)s, q=[], n=0, ok=0, err=0;
document.getElementById('f').onchange=function(){
  for(var i=0;i<this.files.length;i++){q.push(this.files[i]);}
  this.value=''; if(n===0){next();}
};
function maj(){document.getElementById('t').innerHTML=ok+' envoyé(s)'+(err?' · <span class="er">'+err+' erreur(s)</span>':'')
 +(q.length?' · '+q.length+' en attente':'');}
function next(){
  if(!q.length){n=0;maj();return;} n=1; var f=q.shift();
  var li=document.createElement('li'); li.innerHTML=f.name.replace(/</g,'&lt;')+'<div class="bar"><i></i></div>';
  document.getElementById('l').insertBefore(li,document.getElementById('l').firstChild);
  var x=new XMLHttpRequest(); x.open('POST','/envoi?k='+K,true);
  x.setRequestHeader('X-Nom',encodeURIComponent(f.name));
  x.setRequestHeader('X-Date',String(f.lastModified||0));
  x.upload.onprogress=function(e){if(e.lengthComputable){li.getElementsByTagName('i')[0].style.width=(100*e.loaded/e.total)+'%%';}};
  x.onload=function(){ if(x.status==200){ok++;li.innerHTML+=' <span class="ok">✔ '+x.responseText+'</span>';}
     else{err++;li.innerHTML+=' <span class="er">✘ '+(x.responseText||x.status)+'</span>';} maj(); next(); };
  x.onerror=function(){err++;li.innerHTML+=' <span class="er">✘ connexion perdue</span>';maj();next();};
  x.send(f); maj();
}
</script></body></html>"""


class _Handler(BaseHTTPRequestHandler):
    server_version = "PhotoMaster"

    def log_message(self, *a):
        pass

    def _send(self, code: int, text: str, ctype: str = "text/plain; charset=utf-8"):
        b = text.encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(b)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(b)

    def _key_ok(self) -> bool:
        q = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
        return secrets.compare_digest((q.get("k") or [""])[0], self.server.pm.key)

    def do_GET(self):
        path = urllib.parse.urlparse(self.path).path
        if path == "/favicon.ico":
            return self._send(404, "")
        if path != "/" or not self._key_ok():
            return self._send(403, "Code incorrect : scannez à nouveau le QR code affiché par PhotoMaster.")
        pm = self.server.pm
        self._send(200, PAGE % {"lib": html.escape(pm.label), "host": html.escape(socket.gethostname()),
                                "key": '"' + pm.key + '"'}, "text/html; charset=utf-8")

    def do_POST(self):
        if urllib.parse.urlparse(self.path).path != "/envoi" or not self._key_ok():
            return self._send(403, "refusé")
        try:
            length = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            length = 0
        name = safe_name(urllib.parse.unquote(self.headers.get("X-Nom") or "photo.jpg"))
        if Path(name).suffix.lower() not in ALL_EXTENSIONS:
            self._drain(length)
            return self._send(415, "type de fichier non pris en charge")
        if length <= 0 or length > MAX_SIZE:
            self._drain(length)
            return self._send(413, "fichier vide ou trop gros")
        try:
            res = self.server.pm.store(self.rfile, length, name, self.headers.get("X-Date"))
        except OSError as e:
            return self._send(500, f"écriture impossible : {e}")
        self._send(200, res)

    def _drain(self, n):
        while n > 0:
            chunk = self.rfile.read(min(n, 1 << 20))
            if not chunk:
                break
            n -= len(chunk)


class Server:
    """Un seul service de réception à la fois."""
    _current: "Server | None" = None

    def __init__(self, dest_root: Path, label: str = "", port: int = 8765, on_file=None):
        self.dest_root = Path(dest_root)
        self.label = label
        self.port = int(port)
        self.on_file = on_file
        self.key = secrets.token_urlsafe(6).replace("-", "x").replace("_", "y")
        self.httpd: ThreadingHTTPServer | None = None
        self.thread = None
        self.received: list[dict] = []
        self._lock = threading.Lock()

    @classmethod
    def running(cls) -> bool:
        return cls._current is not None and cls._current.httpd is not None

    @property
    def url(self) -> str:
        return f"http://{local_ip() or '127.0.0.1'}:{self.port}/?k={self.key}"

    def start(self):
        if Server._current is not None and Server._current is not self:
            Server._current.stop()
        self.httpd = ThreadingHTTPServer(("0.0.0.0", self.port), _Handler)
        self.httpd.daemon_threads = True
        self.httpd.pm = self
        self.thread = threading.Thread(target=self.httpd.serve_forever, name="reception-wifi", daemon=True)
        self.thread.start()
        Server._current = self
        return self.url

    def stop(self):
        if self.httpd is not None:
            self.httpd.shutdown()
            self.httpd.server_close()
            self.httpd = None
        if Server._current is self:
            Server._current = None

    def store(self, stream, length: int, name: str, date_ms: str | None) -> str:
        day = date.today().isoformat()
        d = self.dest_root / day
        d.mkdir(parents=True, exist_ok=True)
        tmp = d / f".envoi_{secrets.token_hex(4)}.part"
        h = hashlib.md5()
        left = length
        with open(tmp, "wb") as f:
            while left > 0:
                chunk = stream.read(min(left, 1 << 20))
                if not chunk:
                    break
                f.write(chunk)
                h.update(chunk)
                left -= len(chunk)
        if left > 0:
            tmp.unlink(missing_ok=True)
            raise OSError("envoi interrompu")
        md5 = h.hexdigest()
        with self._lock:
            # même fichier déjà reçu (n'importe quel jour) : on ne le garde pas deux fois
            for r in self.received:
                if r["md5"] == md5:
                    tmp.unlink(missing_ok=True)
                    return "déjà reçu"
            for old in self.dest_root.glob(f"*/{Path(name).stem}*{Path(name).suffix}"):
                try:
                    if old.stat().st_size == length and _md5(old) == md5:
                        tmp.unlink(missing_ok=True)
                        return "déjà reçu"
                except OSError:
                    pass
            target = d / name
            k = 1
            while target.exists():
                target = d / f"{Path(name).stem} ({k}){Path(name).suffix}"
                k += 1
            os.replace(tmp, target)
            try:
                ms = int(date_ms or 0)
                if ms > 0:
                    os.utime(target, (time.time(), ms / 1000))
            except (ValueError, OSError):
                pass
            rec = {"path": str(target), "name": target.name, "size": length, "md5": md5, "time": time.time()}
            self.received.append(rec)
        if self.on_file:
            try:
                self.on_file(rec)
            except Exception:
                pass
        return "reçu"


def _md5(p: Path) -> str:
    h = hashlib.md5()
    with open(p, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def dest_for(lib) -> Path:
    return Path(lib.dir) / FOLDER_NAME


def qr_image(text: str, box: int = 8):
    """QR code (image PIL) de l'adresse ; None si le module qrcode manque."""
    try:
        import qrcode  # type: ignore
    except Exception:
        return None
    qr = qrcode.QRCode(border=2, box_size=box, error_correction=qrcode.constants.ERROR_CORRECT_M)
    qr.add_data(text)
    qr.make(fit=True)
    return qr.make_image(fill_color="black", back_color="white").convert("RGB")
