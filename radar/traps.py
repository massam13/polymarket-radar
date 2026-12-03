"""Pièges de règlement : nouveaux marchés dont les règles ne comptent que ce qui arrive APRÈS leur création.

Cas type (Kim Jong Un en Chine, 01/12/26) : le marché est créé ~8 h après l'entrée de Kim en Chine, avec la règle
« visits China between market creation and the specified date ». Le public achète « Oui » à 99 % (il est en Chine !),
puis la cote s'effondre à 3 % quand la règle est lue. Celui qui le voit tôt achète « Non » très bas.

Chaque nouveau marché d'actualité avec cette clause est suivi 48 h. Une seule alerte, quand l'issue « Oui » est (ou
passe) au-dessus de TRAP_HIGH : le public croit l'affaire faite, et « Non » ne coûte presque rien. Reste à vérifier soi-même
que l'événement a bien eu lieu AVANT la création. (TRAP_ALERT_NEW=1 : alerte aussi dès la création, quelle que soit la cote.)
Environ un marché d'actualité avec la clause toutes les 3 h ; la plupart restent bas et ne donnent rien.
"""
from __future__ import annotations

import html
import json
import re
from datetime import datetime

from . import config
from . import polymarket as pm
from .report import paris
from .scoring import is_news_topic

CLAUSE = re.compile(
    r"(between|after|since|from) (the )?(this )?market('s)? (creation|was created|is created|launch)"
    r"|(prior to|before) (the )?(this )?market('s)? (creation|was created|launch)"
    r"|(occurred|occurring|announced|made|taken place) (prior to|before) (the |this )?market",
    re.I)
TRACK_HOURS = 48
# Marchés de cours (« NVDA hit (HIGH) $152 », « Hyperliquid dip to $64 ») : la clause y est normale (seul le cours
# après création compte) et Polymarket les crée en échelle, souvent déjà franchis à 99 % : ce ne sont pas des pièges.
PRICE = re.compile(r"\b(hit|dip to|reach(es)?|close[sd]? (above|below)|trade[sd]? (above|below))\b.{0,20}[$€£]"
                   r"|\((HIGH|LOW)\)|price action|candle|closing price|price of", re.I)


def _ts(iso: str | None) -> int:
    try:
        return int(datetime.fromisoformat(str(iso).replace("Z", "+00:00")).timestamp())
    except ValueError:
        return 0


def clause(desc: str) -> str | None:
    """Phrase des règles qui contient la clause « depuis la création », ou None."""
    m = CLAUSE.search(desc or "")
    if not m:
        return None
    start = max(desc.rfind(".", 0, m.start()) + 1, 0)
    end = desc.find(".", m.end())
    return desc[start:end + 1 if end != -1 else len(desc)].strip()[:300]


def is_price_market(m: dict) -> bool:
    """Marché sur un cours (action, crypto, matière première) : jamais un piège de règlement."""
    ev_slug = (m.get("events") or [{}])[0].get("slug") or ""
    return bool(PRICE.search(m.get("question", "")) or PRICE.search(m.get("description", ""))
                or ev_slug.startswith("what-price-will"))


def yes_price(m: dict) -> float | None:
    try:
        outcomes = json.loads(m.get("outcomes") or "[]")
        prices = [float(p) for p in json.loads(m.get("outcomePrices") or "[]")]
    except (TypeError, ValueError):
        return None
    for o, p in zip(outcomes, prices):
        if str(o).lower() == "yes":
            return p
    return None


def new_markets(since_ts: int, max_pages: int = 8) -> list[dict]:
    """Marchés ouverts créés après since_ts, du plus récent au plus ancien (~200 par heure, 100 par page)."""
    out: list[dict] = []
    for page in range(max_pages):
        batch = pm.get(pm.GAMMA, "/markets", {"closed": "false", "order": "createdAt", "ascending": "false",
                                              "limit": 100, "offset": 100 * page}) or []
        fresh = [m for m in batch if _ts(m.get("createdAt")) > since_ts]
        out += fresh
        if len(batch) < 100 or not fresh:  # l'ordre par createdAt n'est pas strict : on s'arrête quand une page n'a plus rien de neuf
            break
    return out


def message(m: dict, now: int, stage: str, rule: str) -> str:
    e = html.escape
    created = _ts(m.get("createdAt"))
    p = yes_price(m)
    ev = (m.get("events") or [{}])[0].get("slug") or m.get("slug", "")
    head = ("🪤 <b>Piège de règlement possible</b> — nouveau marché" if stage == "new"
            else f"🪤 <b>Piège : le public croit l'affaire faite</b> — « Oui » à {p:.1%}")
    lines = [head, f"<b>{e(m.get('question', ''))}</b>",
             f"Créé le {paris(created, '%d/%m %H:%M')} (il y a {max(0, now - created) // 60} min)"
             + (f" · « Oui » à {p:.1%}" if p is not None and stage == "new" else "")
             + f" · volume {pm_usd(m.get('volume'))}",
             f"Règle : <i>{e(rule)}</i>",
             "À vérifier : l'événement a-t-il déjà eu lieu AVANT la création ? Si oui, il ne compte pas et « Non » gagne "
             "(sauf contestation au règlement UMA).",
             f'<a href="https://polymarket.com/event/{e(ev)}">Voir le marché</a>']
    return "\n".join(lines)


def pm_usd(v) -> str:
    try:
        return f"{float(v or 0):,.0f} $".replace(",", " ")
    except ValueError:
        return "? $"


def check(seen: dict, now: int, fetch_new=None, fetch_market=None) -> list[tuple[str, str]]:
    """(clé, message HTML) pour les nouveaux marchés piégés et ceux dont « Oui » s'envole. Met à jour seen."""
    fetch_new = fetch_new or new_markets
    fetch_market = fetch_market or pm.market_by_condition
    out = []
    last = seen.get("traps:last", {}).get("ts") or now - 3600
    try:
        fresh = fetch_new(last - 300)  # léger chevauchement : dédoublonné par seen
    except Exception as e:
        print(f"::warning title=Pièges KO::{type(e).__name__}: {e}"[:300])
        fresh = None
    if fresh is not None:
        seen["traps:last"] = {"ts": now}
        for m in fresh:
            cid = m.get("conditionId")
            key = f"trap:{cid}"
            if not cid or key in seen:
                continue
            rule = clause(m.get("description", ""))
            ev_slug = (m.get("events") or [{}])[0].get("slug") or m.get("slug", "")
            if not rule or is_price_market(m) or not is_news_topic(m.get("question", ""), set(), m, ev_slug):
                continue
            high = (yes_price(m) or 0) >= config.TRAP_HIGH  # déjà « joué » pour le public dès la création
            seen[key] = {"ts": now, "created": _ts(m.get("createdAt")), "rule": rule, "high": high}
            if high or config.TRAP_ALERT_NEW:
                out.append((f"trapmsg:{cid}:{'high' if high else 'new'}", message(m, now, "high" if high else "new", rule)))
    # Suivi 48 h : alerte quand le public achète « Oui » en masse
    for key, info in list(seen.items()):
        if not key.startswith("trap:") or info.get("high"):
            continue
        if PRICE.search(info.get("rule", "")):  # suivis avant l'exclusion des marchés de cours
            continue
        if now - info.get("created", 0) > TRACK_HOURS * 3600:
            continue
        try:
            m = fetch_market(key[5:])
        except Exception:
            continue
        p = yes_price(m or {})
        if m and p is not None and p >= config.TRAP_HIGH and not m.get("closed"):
            info["high"], info["ts"] = True, now
            out.append((f"trapmsg:{key[5:]}:high", message(m, now, "high", info.get("rule", ""))))
    return out
