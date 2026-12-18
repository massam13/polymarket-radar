"""Repérage de comptes à copier, au même profil que ceux déjà suivis, et fiche de chaque compte.

Fiche d'un compte (30 derniers jours, données publiques Polymarket) : nombre d'ordres, marchés joués (positions
différentes achetées), positions terminées et part de gagnantes, rentabilité avec 1 $ misé sur chacune de ses positions terminées (moyenne des gains
÷ mise de chaque position, comme le bot qui mise pareil partout), rentabilité copiable (la même, sur ses seules
positions achetées entre 20 et 70 %, celles que le bot copie), mise moyenne et médiane, gains, dernier pari, sujets favoris.

Profil recherché (celui de Parkan312, 0xA2770432 et 0x77266604) : rentable sur 30 jours, au moins 65 % de paris
gagnants sur au moins 20 paris réglés, actif presque tous les jours, mise médiane de particulier (5 à 500 $, pas
une baleine), et une bonne part des achats entre 20 et 70 % (là où le bot copie). Candidats tirés des
classements du mois et de la semaine.

Écrit scout.json dans le dossier d'état (lu par les tableaux). Lancé en tâche de fond par le bot de copie,
toutes les REFRESH secondes, ou à la main : python -m radar.scout
"""
from __future__ import annotations

import collections
import json
import statistics
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from . import polymarket as pm

DAYS = 30
VERSION = 6  # change quand la fiche change : le bot refait alors le repérage sans attendre 12 h
REFRESH = 12 * 3600
MAX_SHOWN = 25
MAX_POSITIONS = 10000  # positions terminées lues par statut (Alpharo30 en a ~3 000 en 30 j ; 2 000 tronquait et faussait)
COPY_MIN, COPY_MAX = 0.20, 0.70  # fourchette de prix copiée par le bot (copytrade.MIN_PRICE / MAX_PRICE)
RULES = {"min_resolved": 20, "min_win": 0.65, "min_days": 15, "min_pnl": 0.0, "med_min": 5.0, "med_max": 500.0,
         "min_mid": 0.40, "max_idle_h": 48}


def _pages(path: str, maxn: int, get=pm.get, **params) -> list[dict]:
    out, cur = [], None
    while len(out) < maxn:
        rows, cur = pm._rows(get(pm.DATA, path, {**params, "limit": 500} if cur is None else {**params, "cursor": cur}))
        out += rows
        if not cur or not rows:
            break
    return out


def card(wallet: str, now: int, get=pm.get) -> dict:
    """Fiche d'un compte sur DAYS jours."""
    since = now - DAYS * 86400
    acts = [a for a in _pages("/v2/activity", 3000, get, user=wallet)
            if str(a.get("type", "")).upper() == "TRADE" and pm._ts(a.get("timestamp")) >= since]
    buys = [a for a in acts if str(a.get("side", "")).upper() == "BUY"]
    sizes = [float(a.get("usdc_size") or 0) for a in buys]
    prices = [float(a.get("price") or 0) for a in buys]
    settled: dict[str, float] = {}
    cost: dict[str, float] = {}  # mise totale de chaque position terminée (parts achetées × prix moyen)
    copyable: set[str] = set()  # positions achetées en moyenne dans la fourchette copiée par le bot
    for status in ("CLOSED", "REDEEMABLE", "REDEEMABLE_LOST"):
        for p in _pages("/v2/positions", MAX_POSITIONS, get, user=wallet, status=status, start=since):
            tok = str(p.get("token_id"))
            settled[tok] = float(p.get("realized_pnl") or 0) if status == "CLOSED" \
                else float(p.get("total_pnl") or p.get("realized_pnl") or 0)
            cost[tok] = float(p.get("total_size") or 0) * float(p.get("avg_price") or 0)
            if COPY_MIN <= float(p.get("avg_price") or 0) <= COPY_MAX:
                copyable.add(tok)
    topics = collections.Counter(_topic(a) for a in buys)
    # rentabilité d'une mise de 1 $ sur chaque position (ce que fait le bot), et non pondérée par ses mises
    per = {t: settled[t] / cost[t] for t in settled if cost.get(t, 0) > 0}
    flat = lambda ts: round(sum(per[t] for t in ts) / len(ts), 4) if ts else None
    return {
        "wallet": wallet.lower(),
        "name": next((a.get("name") or a.get("pseudonym") for a in acts if a.get("name") or a.get("pseudonym")), None),
        "trades": len(acts), "buys": len(buys),
        "markets": len({str(a.get("token_id") or a.get("asset") or a.get("condition_id")) for a in buys}),
        "days": len({time.strftime("%Y-%m-%d", time.gmtime(pm._ts(a.get("timestamp")))) for a in acts}),
        "avg": round(statistics.mean(sizes), 2) if sizes else 0.0,
        "med": round(statistics.median(sizes), 2) if sizes else 0.0,
        "mid": round(sum(1 for x in prices if 0.2 <= x <= 0.7) / len(prices), 3) if prices else 0.0,
        "resolved": len(settled), "wins": sum(1 for v in settled.values() if v > 0),
        "pnl": round(sum(settled.values()), 2),
        "staked": round(sum(cost.values()), 2),
        "roi": flat(list(per)),
        "copy_n": len(copyable), "copy_wins": sum(1 for t in copyable if settled[t] > 0),
        "copy_roi": flat([t for t in per if t in copyable]),
        "last": max((pm._ts(a.get("timestamp")) for a in acts), default=0),
        "topics": [t for t, _ in topics.most_common(3) if t],
    }


def _topic(a: dict) -> str:
    """Sujet lisible d'un pari : début du titre, sans la date ni la question."""
    t = (a.get("title") or a.get("event_slug") or "").strip()
    for sep in (" - ", "?", ":"):
        t = t.split(sep)[0]
    return t[:40]


def fits(c: dict, now: int) -> bool:
    r = RULES
    return (c["resolved"] >= r["min_resolved"] and c["wins"] / max(c["resolved"], 1) >= r["min_win"]
            and c["days"] >= r["min_days"] and c["pnl"] > r["min_pnl"] and r["med_min"] <= c["med"] <= r["med_max"]
            and c["mid"] >= r["min_mid"] and now - c["last"] <= r["max_idle_h"] * 3600)


def board(get=pm.get) -> dict[str, str]:
    """Comptes des classements du mois et de la semaine (gains) : adresse -> pseudo."""
    out: dict[str, str] = {}
    for period in ("month", "week"):
        for row in _pages("/v2/leaderboard", 200, get, time_period=period, sort_by="PNL"):
            w = str(row.get("user_id") or "").lower()
            if w.startswith("0x"):
                out.setdefault(w, row.get("user_name") or w[:10])
    return out


def rank(c: dict) -> tuple:
    """Tri des candidats : rentabilité copiable d'abord (celle qu'on aurait en le copiant), gains ensuite."""
    r = c.get("copy_roi")
    return (r is None, -(r or 0), -c["pnl"])


def scan(followed: dict[str, str], now: int, get=pm.get, workers: int = 6) -> dict:
    """Fiches des comptes suivis + candidats au même profil, triés par rentabilité copiable."""
    names = board(get)
    pool = list(dict.fromkeys(list(followed) + list(names)))

    def one(w):
        try:
            return card(w, now, get)
        except Exception as e:
            print(f"::warning title=Repérage KO::{w[:10]} : {type(e).__name__}: {e}"[:300], flush=True)
            return None

    with ThreadPoolExecutor(workers) as ex:
        cards = [c for c in ex.map(one, pool) if c]
    for c in cards:
        c["name"] = followed.get(c["wallet"]) or names.get(c["wallet"]) or c["name"] or c["wallet"][:10]
    mine = {c["wallet"]: c for c in cards if c["wallet"] in followed}
    cands = sorted((c for c in cards if c["wallet"] not in followed and fits(c, now)), key=rank)
    return {"v": VERSION, "ts": now, "days": DAYS, "rules": RULES, "followed": mine, "candidates": cands[:MAX_SHOWN],
            "scanned": len(cards)}


def refresh(path: Path, followed: dict[str, str], now: int | None = None, get=pm.get) -> dict:
    now = int(now or time.time())
    res = scan(followed, now, get)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(res, ensure_ascii=False, indent=1))
    tmp.replace(path)
    return res


def load(path: Path) -> dict:
    try:
        return json.loads(path.read_text())
    except (OSError, ValueError):
        return {}


_running = threading.Lock()


def refresh_in_background(path: Path, followed: dict[str, str]) -> bool:
    """Lance un repérage sans bloquer la copie. False s'il en tourne déjà un."""
    if not _running.acquire(blocking=False):
        return False

    def go():
        try:
            refresh(path, dict(followed))
            print(f"{time.strftime('%d/%m %H:%M:%S')} [repérage] terminé", flush=True)
        except Exception as e:
            print(f"::warning title=Repérage KO::{type(e).__name__}: {e}"[:300], flush=True)
        finally:
            _running.release()

    threading.Thread(target=go, daemon=True).start()
    return True


if __name__ == "__main__":
    from .copytrade import STATE_DIR, current_leaders
    r = refresh(STATE_DIR / "scout.json", current_leaders())
    print(f"{r['scanned']} comptes passés en revue, {len(r['candidates'])} au même profil")
    for c in r["candidates"]:
        print(f"  {c['name'][:22]:22} {c['resolved']:4} réglés {c['wins'] / max(c['resolved'], 1):5.0%} "
              f"méd {c['med']:7.0f} $  gains {c['pnl']:+10.0f} $  {', '.join(c['topics'])[:60]}")
