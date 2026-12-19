"""Petit serveur local des tableaux de bord, avec le bouton marche / arrêt du réel.

Lancé dans le service de copie (radar.copytrade --loop), seulement sur 127.0.0.1:PORT :
  http://127.0.0.1:8790/          tableau de la simulation
  http://127.0.0.1:8790/reel      tableau du réel (avec le bouton)
POST /api/live {"on": true|false, "confirm": "OUI", "token": …} crée ou supprime le fichier COPY_LIVE.
POST /api/update {"token": …} met à jour le bot depuis GitHub (le serveur s'il y en a un, voir scripts/self_update.sh).
Protections : écoute locale seulement, Host et Origin vérifiés (un autre site ne peut pas appuyer à ta place),
jeton secret lu dans un fichier que seul ton compte peut lire, et « OUI » exigé pour lancer.

Deux Macs : si le fichier REMOTE (ex. « tim@Mac-serveur.local ») existe dans le dossier d'état, ce Mac ne passe
jamais d'ordre lui-même. Son bouton et sa page Réel sont relayés au serveur par SSH, avec une clé dédiée que le
serveur limite à quelques commandes (voir scripts/copy_remote_setup.sh) :
  python -m radar.control status|on|off|page|follow 0x…|unfollow 0x…   (côté serveur, via scripts/copy_remote_cmd.sh)
  update                                                                  (côté serveur : scripts/self_update.sh)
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

from . import follow

PORT = 8790
SSH_KEY = Path.home() / ".ssh" / "polymarket_radar"
TOKEN_MARK = "@@JETON@@"  # remplace le jeton du serveur dans la page relayée (il ne quitte jamais le serveur)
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
    try:  # 44 = élément introuvable ; un trousseau verrouillé (session SSH) ne prouve pas que la clé manque
        ok = subprocess.run(["/usr/bin/security", "find-generic-password", "-s", "polymarket-radar", "-a", "poly_private_key"],
                            capture_output=True, timeout=10).returncode != 44
    except Exception:
        ok = True
    return (True, "") if ok else (False, "clé du portefeuille absente du trousseau : lance d'abord scripts/copy_live_setup.sh")


def switch(on: bool, live_flag: Path, stop_flag: Path, check_ready=ready) -> tuple[int, dict]:
    """Allume ou coupe le réel sur CE Mac (fichier COPY_LIVE). Le bot le voit en moins de 5 s."""
    if on:
        ok, why = check_ready()
        if not ok:
            return 409, {"ok": False, "error": why}
        stop_flag.unlink(missing_ok=True)
        live_flag.touch()
        return 200, {"ok": True, "live": True}
    live_flag.unlink(missing_ok=True)
    return 200, {"ok": True, "live": False}


def set_leader(state_dir: Path, wallet: str, on: bool) -> tuple[bool, str]:
    """Ajoute ou retire un compte copié ; le pseudo vient de la fiche du repérage (scout.json) s'il y est."""
    name = None
    try:
        sc = json.loads((state_dir / "scout.json").read_text())
        name = next((c.get("name") for c in sc.get("candidates", []) if c.get("wallet") == wallet), None) \
            or (sc.get("followed", {}).get(wallet) or {}).get("name")
    except (OSError, ValueError, AttributeError):
        pass
    return follow.change(state_dir / "leaders.json", wallet, on, name)


def remote(state_dir: Path) -> str | None:
    """Adresse SSH du Mac serveur si ce Mac le pilote (fichier REMOTE), sinon None."""
    try:
        host = (state_dir / "REMOTE").read_text().strip()
    except OSError:
        return None
    return host or None


def ssh(host: str, cmd: str, timeout: int = 20) -> bytes:
    """Une commande sur le serveur avec la clé dédiée (le serveur n'accepte que la liste de remote.sh)."""
    r = subprocess.run(["/usr/bin/ssh", "-i", str(SSH_KEY), "-o", "IdentitiesOnly=yes", "-o", "BatchMode=yes",
                        "-o", "ConnectTimeout=5", host, cmd], capture_output=True, timeout=timeout)
    if r.returncode != 0 and not r.stdout:
        raise RuntimeError((r.stderr.decode(errors="replace").strip().splitlines() or ["échec SSH"])[-1][:200])
    return r.stdout


UPDATE_TIMEOUT = 300


def start_update(state_dir: Path, via: str) -> tuple[int, dict]:
    """Lance la mise à jour de CE Mac (app/update.sh), détachée : elle redémarre le bot qui l'a lancée."""
    script = state_dir / "app" / "update.sh"
    if not script.exists():
        return 409, {"ok": False, "error": "script de mise à jour absent : fais une fois git pull + install_local_watch.sh"}
    subprocess.Popen(["/bin/sh", str(script), via], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                     stderr=subprocess.DEVNULL, start_new_session=True)
    return 200, {"ok": True, "started": True}


def last_update(state_dir: Path) -> dict:
    try:
        return json.loads((state_dir / "update.json").read_text())
    except (OSError, ValueError):
        return {}


def remote_json(host: str, cmd: str, run=ssh) -> tuple[int, dict]:
    try:
        out = json.loads(run(host, cmd) or b"{}")
    except Exception as e:
        return 502, {"ok": False, "error": f"serveur injoignable ({host}) : {e}"[:300]}
    return (200 if out.get("ok") else 409), out


def handler(state_dir: Path, live_flag: Path, stop_flag: Path, secret: str, check_ready=ready, run=ssh):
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
            host = remote(state_dir)
            if host and name == "tableau-reel.html":  # le réel tourne sur le serveur : on affiche SA page
                try:
                    page = fetch_page(run, host, "page")
                except Exception as e:
                    return self._send(502, html_msg(f"Mac serveur injoignable ({host}) : {e}. Le réel ne se pilote que "
                                                    "sur le serveur ; ce Mac ne passe jamais d'ordre."), "text/html; charset=utf-8")
                page = page.replace(TOKEN_MARK.encode(), secret.encode())
                return self._send(200, banner(page, host), "text/html; charset=utf-8")
            if host:  # simulation : celle du serveur (sous VPN) ; la locale seulement s'il ne répond pas
                try:
                    page = fetch_page(run, host, "simpage")
                    page = page.replace(TOKEN_MARK.encode(), secret.encode())
                    return self._send(200, banner(page, host, "Simulation du Mac serveur"), "text/html; charset=utf-8")
                except Exception as e:
                    why = str(e)
                try:
                    page = (state_dir / name).read_bytes()
                except OSError:
                    return self._send(503, "Tableau pas encore écrit, réessaie dans 15 s".encode(), "text/plain; charset=utf-8")
                why = "pas encore à jour, envoie /maj" if "refusée" in why else f"injoignable ({why[:120]})"
                return self._send(200, banner(page, host, f"Serveur {why} — simulation de CE Mac, "
                                              "figée s'il n'a pas accès à Polymarket", "#c62f30"), "text/html; charset=utf-8")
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
            if self.path not in ("/api/live", "/api/leaders", "/api/update"):
                return self._json(404, {"ok": False, "error": "inconnu"})
            try:
                req = json.loads(raw or b"{}") if raw is not None else None
            except ValueError:
                req = None
            if not isinstance(req, dict):
                return self._json(400, {"ok": False, "error": "demande illisible"})
            if not hmac.compare_digest(str(req.get("token", "")), secret):
                return self._json(403, {"ok": False, "error": "jeton invalide : recharge la page"})
            if self.path == "/api/update":  # le serveur s'il y en a un (attend le résultat), sinon ce Mac (détaché)
                host = remote(state_dir)
                if host:
                    long_run = (lambda h, c: run(h, c, timeout=UPDATE_TIMEOUT)) if run is ssh else run
                    return self._json(*remote_json(host, "update", long_run))
                return self._json(*start_update(state_dir, "page"))
            if self.path == "/api/leaders":
                if not isinstance(req.get("on"), bool) or not follow.WALLET.fullmatch(str(req.get("wallet", "")).lower()):
                    return self._json(400, {"ok": False, "error": "demande incomplète"})
                wallet = str(req["wallet"]).lower()
                host = remote(state_dir)
                if host:  # le serveur d'abord (c'est lui qui passe les ordres), puis la simulation de ce Mac
                    code, out = remote_json(host, ("follow " if req["on"] else "unfollow ") + wallet, run)
                    if not out.get("ok"):
                        return self._json(code, out)
                ok, why = set_leader(state_dir, wallet, req["on"])
                return self._json(200 if ok else 409, {"ok": ok, "error": why})
            if req.get("on") is True and req.get("confirm") != "OUI":
                return self._json(400, {"ok": False, "error": "confirmation manquante"})
            if not isinstance(req.get("on"), bool):
                return self._json(400, {"ok": False, "error": "demande incomplète"})
            host = remote(state_dir)
            if host:
                return self._json(*remote_json(host, "on" if req["on"] else "off", run))
            return self._json(*switch(req["on"], live_flag, stop_flag, check_ready))
    return H


def html_msg(text: str) -> bytes:
    import html as h
    return (f'<!doctype html><meta charset="utf-8"><title>Copie de paris</title><body style="font:16px system-ui;'
            f'max-width:640px;margin:60px auto;padding:0 20px"><p>⚠ {h.escape(text)}</p>'
            f'<p><a href="/reel">Réessayer</a> · <a href="/">Simulation de ce Mac</a></p>').encode()


def fetch_page(run, host: str, cmd: str) -> bytes:
    """Page HTML du serveur par SSH ; erreur si la réponse n'est pas du HTML (commande refusée, tableau absent…)."""
    page = run(host, cmd)
    if not page.lstrip().startswith(b"<"):
        raise RuntimeError(page.decode(errors="replace").strip()[:200] or "page vide")
    return page


def banner(page: bytes, host: str, what: str = "", color: str = "#257de0") -> bytes:
    """Bandeau en haut de la page relayée, pour savoir quel Mac on regarde."""
    import html as h
    i = page.find(b"<body")
    j = page.find(b">", i) + 1 if i >= 0 else 0
    text = h.escape(what) if what else f"Réel du Mac serveur ({h.escape(host)}) — le bouton agit sur lui"
    if what and what.startswith("Simulation"):
        text += f" ({h.escape(host)})"
    tag = f'<div style="font:13px system-ui;padding:6px 12px;background:{color};color:#fff">{text}</div>'.encode()
    return page[:j] + tag + page[j:] if j else tag + page


def serve(state_dir: Path, live_flag: Path, stop_flag: Path) -> ThreadingHTTPServer | None:
    """Démarre le serveur en tâche de fond. None si le port est pris (les pages restent lisibles en fichier)."""
    try:
        srv = ThreadingHTTPServer(("127.0.0.1", PORT), handler(state_dir, live_flag, stop_flag, token(state_dir)))
    except OSError as e:
        print(f"::warning title=Tableau KO::serveur local indisponible ({e})", flush=True)
        return None
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv


def main(argv: list[str] | None = None) -> int:
    """Côté serveur, appelé par la clé SSH du portable : status | on | off | page | simpage. Répond en JSON (page : HTML)."""
    import sys
    from radar.copytrade import LIVE_FLAG, STATE_DIR, STOP_FLAG
    args = argv if argv is not None else sys.argv[1:]
    cmd = args[0] if args else ""
    if cmd in ("follow", "unfollow"):
        wallet = (args[1] if len(args) > 1 else "").lower()
        if not follow.WALLET.fullmatch(wallet):
            print(json.dumps({"ok": False, "error": "adresse invalide"}))
            return 1
        ok, why = set_leader(STATE_DIR, wallet, cmd == "follow")
        print(json.dumps({"ok": ok, "error": why}, ensure_ascii=False))
        return 0 if ok else 1
    if cmd in ("page", "simpage"):
        try:
            page = (STATE_DIR / ("tableau-reel.html" if cmd == "page" else "tableau-simulation.html")).read_text(encoding="utf-8")
        except OSError:
            print("tableau pas encore écrit, réessaie dans 15 s")
            return 1
        sys.stdout.write(page.replace(token(STATE_DIR), TOKEN_MARK))
        return 0
    if cmd in ("on", "off"):
        code, out = switch(cmd == "on", LIVE_FLAG, STOP_FLAG)
    elif cmd == "status":
        out = {"ok": True, "live": LIVE_FLAG.exists(), "stopped": STOP_FLAG.exists()}
    else:
        out = {"ok": False, "error": "commande inconnue"}
    print(json.dumps(out, ensure_ascii=False))
    return 0 if out.get("ok") else 1


if __name__ == "__main__":
    raise SystemExit(main())
