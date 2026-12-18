"""Alerte de cote sur des marchés choisis : prévient quand l'issue suivie monte, quel que soit le volume du marché.

Les alertes de mouvement du radar ne regardent que les marchés à plus de 100 k$ de volume 24 h ; un petit marché
où l'on a une position peut donc bouger sans rien déclencher. Ici, pour chaque marché de MARKETS :
- on garde une référence : le plus bas vu depuis la dernière alerte ;
- dès que la cote dépasse la référence d'au moins RISE points, on alerte et la référence repart de là.
Une montée lente (70 → 73 % sur une journée) alerte donc aussi : c'est voulu, ce qui compte est le niveau atteint.
"""
from __future__ import annotations

import html
import json

from . import polymarket as pm

# slug du marché (Gamma), issue à suivre, montée en points (0.03 = +3 points) qui déclenche l'alerte
MARKETS = [
    {"slug": "will-variational-launch-a-token-by-december-31-2026-577-621", "outcome": "Yes", "rise": 0.03,
     "label": "Variational token d'ici le 31/12", "event": "will-variational-launch-a-token-in-2025",
     "why": "guetter l'annonce du token (remis le 18/12)"},
]


def price(m: dict, outcome: str) -> float | None:
    """Cote de l'issue : milieu de la fourchette si elle est serrée, sinon le prix affiché par Polymarket."""
    outcomes = json.loads(m.get("outcomes") or "[]")
    prices = [float(p) for p in json.loads(m.get("outcomePrices") or "[]")]
    if outcome not in outcomes or len(prices) != len(outcomes):
        return None
    i = outcomes.index(outcome)
    bid, ask = m.get("bestBid"), m.get("bestAsk")
    if bid not in (None, "") and ask not in (None, "") and float(ask) - float(bid) <= 0.05:
        mid = (float(bid) + float(ask)) / 2  # fourchette donnée pour la première issue
        return mid if i == 0 else 1 - mid
    return prices[i]


def fetch_market(slug: str) -> dict:
    rows = pm.get(pm.GAMMA, "/markets", {"slug": slug})
    if not rows:
        raise RuntimeError(f"marché introuvable : {slug}")
    return rows[0]


def message(cfg: dict, ref: float, now_p: float, m: dict) -> str:
    e = html.escape
    url = f"https://polymarket.com/event/{cfg.get('event') or m.get('slug')}"
    bid, ask = m.get("bestBid"), m.get("bestAsk")
    spread = f" · achat {float(ask):.1%} / vente {float(bid):.1%}" if bid not in (None, "") and ask not in (None, "") else ""
    return (f"📈 <b>La cote monte : {e(cfg['label'], quote=False)}</b>\n"
            f"« {e(cfg['outcome'])} » {ref:.1%} → <b>{now_p:.1%}</b> (+{(now_p - ref) * 100:.1f} pts){spread}\n"
            + (f"Suivi : {e(cfg['why'], quote=False)}\n" if cfg.get("why") else "")
            + f'<a href="{e(url)}">Voir le marché</a>')


def check(seen: dict, now: int, fetch=None, markets: list[dict] | None = None) -> list[tuple[str, str]]:
    """(clé, message) pour chaque marché suivi dont l'issue a monté d'au moins « rise ». Met à jour seen."""
    fetch = fetch or fetch_market
    out = []
    for cfg in MARKETS if markets is None else markets:
        key = f"price:{cfg['slug']}"
        prev = seen.get(key)
        try:
            m = fetch(cfg["slug"])
            p = price(m, cfg["outcome"])
            if p is None:
                raise RuntimeError(f"issue « {cfg['outcome']} » introuvable")
        except Exception as e:
            print(f"::warning title=Alerte de cote KO::{cfg['label']} : {type(e).__name__}: {e}"[:300])
            if prev:
                prev["ts"] = now
            continue
        if m.get("closed"):
            seen.pop(key, None)
            continue
        ref = p if prev is None else min(prev["ref"], p)
        if prev is not None and p - prev["ref"] >= cfg["rise"] - 1e-9:
            out.append((key, message(cfg, prev["ref"], p, m)))
            ref = p
        seen[key] = {"ts": now, "ref": ref, "last": p}
    return out
