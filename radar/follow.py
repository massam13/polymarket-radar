"""Liste des comptes copiés, modifiable depuis les tableaux (cases à cocher) : leaders.json dans le dossier d'état.
Sans fichier, ce sont les comptes d'origine (DEFAULT)."""
from __future__ import annotations

import json
import re
from pathlib import Path

DEFAULT = {
    "0xe8ca3f758c93f44f3ec210542ab78afb7c0bcccb": "Parkan312",
    "0xa2770432a5e6bd24c347c976b0d815db1f2c1182": "0xA2770432",
    "0x77266604e63f5caf08d19caebae0c563ce064aee": "0x77266604",
}
WALLET = re.compile(r"0x[0-9a-f]{40}")
MAX_FOLLOWED = 20  # monté de 15 à 20 le 20/12 à la demande de Tim


def load(path: Path) -> dict[str, str]:
    try:
        data = json.loads(path.read_text())
    except (OSError, ValueError):
        return dict(DEFAULT)
    return {w.lower(): str(n)[:40] for w, n in data.items() if WALLET.fullmatch(str(w).lower())} if isinstance(data, dict) \
        else dict(DEFAULT)


def change(path: Path, wallet: str, on: bool, name: str | None = None) -> tuple[bool, str]:
    """Ajoute (on) ou retire un compte. (ok, message)."""
    wallet = str(wallet or "").strip().lower()
    if not WALLET.fullmatch(wallet):
        return False, "adresse invalide"
    cur = load(path)
    if on:
        if wallet not in cur and len(cur) >= MAX_FOLLOWED:
            return False, f"déjà {MAX_FOLLOWED} comptes copiés : retires-en un d'abord"
        cur[wallet] = (name or cur.get(wallet) or wallet[:10])[:40]
    else:
        if wallet in cur and len(cur) == 1:
            return False, "il faut garder au moins un compte copié"
        cur.pop(wallet, None)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(cur, ensure_ascii=False, indent=1))
    tmp.replace(path)
    return True, ""
