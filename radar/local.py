"""Veille locale à la minute, sur le Mac : veille de sites + alerte de cote, en plus du radar GitHub (15 min).

Lancée toutes les 30 s par launchd (scripts/install_local_watch.sh), seulement quand le Mac est allumé et réveillé.
État dans ~/Library/Application Support/polymarket-radar/local_seen.json (indépendant de state/ du dépôt).
Les messages commencent par ⚡ pour les distinguer de ceux du radar GitHub ; ceux de la copie de paris (radar/copytrade.py, service à part) par 🤖.
Clé et conversation Telegram : lues dans le trousseau par scripts/local_watch.sh, jamais écrites sur disque.
"""
from __future__ import annotations

import argparse
import json
import os
import time
from pathlib import Path

from . import config, notify, pricewatch, sitewatch

STATE_DIR = Path(os.environ.get("RADAR_LOCAL_STATE", "~/Library/Application Support/polymarket-radar")).expanduser()
SEEN = STATE_DIR / "local_seen.json"


def load() -> dict:
    try:
        return json.loads(SEEN.read_text())
    except (OSError, ValueError):
        return {}


def save(seen: dict, now: int) -> None:
    STATE_DIR.mkdir(parents=True, exist_ok=True)
    keep = {k: v for k, v in seen.items() if now - v.get("ts", 0) < 7 * 86400}
    tmp = SEEN.with_suffix(".tmp")
    tmp.write_text(json.dumps(keep, indent=1, sort_keys=True) + "\n")
    tmp.replace(SEEN)


def run(dry_run: bool = False) -> int:
    now = int(time.time())
    seen = load()
    alerts = (sitewatch.check(seen, now) if config.SITEWATCH_ENABLED else []) + pricewatch.check(seen, now)
    for _, text in alerts:
        text = "⚡ " + text
        print(time.strftime("%d/%m %H:%M:%S"), text.replace("\n", " | "))
        if not dry_run:
            sent = notify.send(text, as_html=True)
            if not sent:
                print("::warning::aucun canal d'envoi (clé Telegram absente du trousseau ?)")
    if not dry_run:
        save(seen, now)
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--dry-run", action="store_true", help="n'envoie rien et n'enregistre pas l'état")
    ap.add_argument("--test", action="store_true", help="envoie seulement un message de test sur Telegram")
    args = ap.parse_args()
    if args.test:
        sent = notify.send("⚡ <b>Veille locale branchée</b> : prête (aucun site ni marché suivi pour l'instant).", as_html=True)
        print("Envoyé sur : " + (", ".join(sent) or "rien (clé ou conversation absente du trousseau)"))
        return 0 if sent else 1
    return run(args.dry_run)


if __name__ == "__main__":
    raise SystemExit(main())
