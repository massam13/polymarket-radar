"""Petit serveur local des tableaux de bord, avec le bouton marche / arrêt du réel.

Lancé dans le service de copie (radar.copytrade --loop), seulement sur 127.0.0.1:PORT :
  http://127.0.0.1:8790/          tableau de la simulation
  http://127.0.0.1:8790/reel      tableau du réel (avec le bouton)
POST /api/live {"on": true|false, "confirm": "OUI", "token": …} crée ou supprime le fichier COPY_LIVE.
Protections : écoute locale seulement, Host et Origin vérifiés (un autre site ne peut pas appuyer à ta place),
jeton secret lu dans un fichier que seul ton compte peut lire, et « OUI » exigé pour lancer.
"""
from __future__ import annotations

import hmac
import importlib.util
import json
import os
import secrets
import subprocess
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

PORT = 8790
HOSTS = {f"127.0.0.1:{PORT}", f"localhost:{PORT}"}
PAGES = {"/": "tableau-simulation.html", "/simulation": "tableau-simulation.html", "/reel": "tableau-reel.html",
         "/tableau-simulation.html": "tableau-simulation.html", "/tableau-reel.html": "tableau-reel.html"}


def token(state_dir: Path) -> str:
    path = state_dir / "ui_token"
    try:
        return path.read_text().strip()
    except OSError:
        state_dir.mkdir(parents=True, exist_ok=True)
        t = secrets.token_urlsafe(24)
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w") as f:
            f.write(t)
        return t


def ready() -> tuple[bool, str]:
    """Le réel peut-il être lancé ? (bibliothèque présente, clé rangée dans le trousseau)."""
    if importlib.util.find_spec("polymarket") is None:
        return False, "bibliothèque Polymarket absente : lance d'abord scripts/copy_live_setup.sh"
    try:
        ok = subprocess.run(["/usr/bin/security", "find-generic-password", "-s", "polymarket-radar", "-a", "poly_private_key"],
                            capture_output=True, timeout=10).returncode == 0
    except Exception:
        ok = False
    return (True, "") if ok else (False, "clé du portefeuille absente du trousseau : lance d'abord scripts/copy_live_setup.sh")


def handler(state_dir: Path, live_flag: Path, stop_flag: Path, secret: str, check_ready=ready):
    class H(BaseHTTPRequestHandler):
        def log_message(self, *args):  # pas de bruit dans le journal
            pass

        def _send(self, code: int, body: bytes, ctype: str = "application/json; charset=utf-8"):
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Frame-Options", "DENY")
            self.end_headers()
            self.wfile.write(body)

        def _json(self, code: int, obj: dict):
            self._send(code, json.dumps(obj, ensure_ascii=False).encode())

        def do_GET(self):
            if self.headers.get("Host") not in HOSTS:
                return self._send(403, b"{}")
            name = PAGES.get(self.path.split("?")[0])
            if not name:
                return self._send(404, "Page inconnue".encode(), "text/plain; charset=utf-8")
            try:
                return self._send(200, (state_dir / name).read_bytes(), "text/html; charset=utf-8")
            except OSError:
                return self._send(503, "Tableau pas encore écrit, réessaie dans 15 s".encode(), "text/plain; charset=utf-8")

        def do_POST(self):
            try:  # corps lu avant toute réponse, sinon la connexion peut être coupée avant que la réponse arrive
                n = min(int(self.headers.get("Content-Length") or 0), 4096)
                raw = self.rfile.read(n)
            except ValueError:
                raw = None
            if self.headers.get("Host") not in HOSTS or self.headers.get("Origin") not in {f"http://{h}" for h in HOSTS}:
                return self._json(403, {"ok": False, "error": "demande refusée (origine)"})
            if self.path != "/api/live":
                return self._json(404, {"ok": False, "error": "inconnu"})
            try:
                req = json.loads(raw or b"{}") if raw is not None else None
            except ValueError:
                req = None
            if not isinstance(req, dict):
                return self._json(400, {"ok": False, "error": "demande illisible"})
            if not hmac.compare_digest(str(req.get("token", "")), secret):
                return self._json(403, {"ok": False, "error": "jeton invalide : recharge la page"})
            if req.get("on") is True:
                if req.get("confirm") != "OUI":
                    return self._json(400, {"ok": False, "error": "confirmation manquante"})
                ok, why = check_ready()
                if not ok:
                    return self._json(409, {"ok": False, "error": why})
                stop_flag.unlink(missing_ok=True)
                live_flag.touch()
                return self._json(200, {"ok": True, "live": True})
            if req.get("on") is False:
                live_flag.unlink(missing_ok=True)
                return self._json(200, {"ok": True, "live": False})
            return self._json(400, {"ok": False, "error": "demande incomplète"})
    return H


def serve(state_dir: Path, live_flag: Path, stop_flag: Path) -> ThreadingHTTPServer | None:
    """Démarre le serveur en tâche de fond. None si le port est pris (les pages restent lisibles en fichier)."""
    try:
        srv = ThreadingHTTPServer(("127.0.0.1", PORT), handler(state_dir, live_flag, stop_flag, token(state_dir)))
    except OSError as e:
        print(f"::warning title=Tableau KO::serveur local indisponible ({e})", flush=True)
        return None
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv
