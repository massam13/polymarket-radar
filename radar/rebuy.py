"""« Il a remis » : un compte récent déjà repéré remise sur la même issue dans les jours qui suivent.

L'initié de Maduro avait étalé ses mises sur plusieurs jours ; chaque mise prise seule pouvait rester sous le radar.
On relit donc, à chaque scan, les comptes notés ≥ REBUY_MIN_SCORE depuis REBUY_DAYS jours, et on prévient quand ils
ont au moins doublé leur mise sans rien revendre. C'est une information, pas un signal fort : rejouée du
25/11/26 au 02/01/27, la règle aurait envoyé 14 messages, dont 13 sur des paris terminés et 1 seul gagné.
"""
from __future__ import annotations

import html
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime

from . import config
from . import polymarket as pm
from .report import paris
from .scoring import fmt_usd

FETCHERS = 6
SAME_BET = 1800        # s : les ordres qui suivent de près le pari repéré en font partie
STAKE_GAP = 3600       # s sans achat = nouvelle mise
LATE = 3 * 3600        # s : pari repéré depuis plus longtemps et jamais suivi (mise en service) → on part de maintenant
SHOWN = 6              # mises détaillées dans le message


def tracked(candidates: list[dict], now: int) -> dict[str, dict]:
    """Paris à suivre, par clé ; on garde la première fois où chacun a été repéré avec le profil voulu."""
    out: dict[str, dict] = {}
    for c in candidates:
        if (now - c.get("ts", 0) <= config.REBUY_DAYS * 86400 and c.get("score", 0) >= config.REBUY_MIN_SCORE
                and not c.get("busy") and c.get("age_days") is not None and c["age_days"] < config.REBUY_MAX_AGE
                and (c.get("markets_traded") or 99) <= config.REBUY_MAX_MARKETS):
            out.setdefault(c["key"], c)
    return out


def position(acts: list[dict], c: dict) -> dict:
    """Achats sur l'issue suivie (triés), montant revendu, et montant acheté sur l'issue opposée."""
    buys, sold, other = [], 0.0, 0.0
    for a in acts:
        if (str(pm._pick(a, "type", default="")).upper() != "TRADE"
                or pm._pick(a, "condition_id", "conditionId", default="") != c["condition_id"]):
            continue
        cash = float(pm._pick(a, "usdc_size", "usdcSize", default=0) or 0)
        shares = float(pm._pick(a, "size", default=0) or 0)
        side = str(pm._pick(a, "side", default="")).upper()
        if pm._pick(a, "outcome", default="") != c["outcome"]:
            other += cash if side == "BUY" else 0
        elif side == "BUY":
            buys.append((pm._ts(pm._pick(a, "timestamp", default=0)), cash, shares))
        else:
            sold += cash
    return {"buys": sorted(buys), "sold": sold, "other": other}


def stakes(buys: list[tuple]) -> list[dict]:
    """Ordres regroupés en mises : une heure sans achat ouvre une nouvelle mise."""
    out: list[dict] = []
    for ts, cash, shares in buys:
        if not out or ts - out[-1]["last"] > STAKE_GAP:
            out.append({"first": ts, "last": ts, "cash": 0.0, "shares": 0.0})
        s = out[-1]
        s["last"], s["cash"], s["shares"] = ts, s["cash"] + cash, s["shares"] + shares
    return out


def step(c: dict, acts: list[dict], mem: dict | None, now: int) -> tuple[dict, dict | None]:
    """Nouvelle mémoire ({"ref", "until"} : total et date déjà signalés) et position si le compte a remis, sinon None."""
    pos = position(acts, c)
    buys = pos["buys"]
    total = sum(b[1] for b in buys)
    if mem is None:
        until = now if now - c["ts"] > LATE else c["last_ts"] + SAME_BET
        mem = {"ref": sum(b[1] for b in buys if b[0] <= until), "until": until}
    ref, until = mem["ref"], mem["until"]
    new = [b for b in buys if b[0] > until]
    added, shares = sum(b[1] for b in new), sum(b[2] for b in new)
    if (ref <= 0 or added < config.REBUY_MIN_CASH or total < ref * config.REBUY_FACTOR
            or added > config.MAX_PRICE * shares                      # remise alors que l'issue n'est plus improbable
            or max(pos["sold"], pos["other"]) > config.REBUY_MAX_SOLD * total):
        return mem, None
    return {"ref": total, "until": buys[-1][0]}, {**pos, "total": total, "added": added}


def ending_soon(market: dict | None, now: int) -> bool:
    """Marché encore ouvert qui finit dans moins de REBUY_MAX_END jours (date inconnue ou dépassée : on garde)."""
    if (market or {}).get("closed"):
        return False
    try:
        end = datetime.fromisoformat(str((market or {}).get("endDate")).replace("Z", "+00:00")).timestamp()
    except ValueError:
        return True
    return end - now <= config.REBUY_MAX_END * 86400


def message(c: dict, hit: dict) -> str:
    e, st = html.escape, stakes(hit["buys"])
    days = (st[-1]["last"] - st[0]["first"]) // 86400 + 1
    n = f"{len(st)}e mise" if len(st) > 1 else "mise renforcée"
    shares = sum(s["shares"] for s in st)
    lines = [f"🔁 <b>Il a remis : {n} en {days} jour{'s' if days > 1 else ''}, {fmt_usd(hit['total'])} au total</b>",
             f'<a href="https://polymarket.com/event/{e(c.get("event_slug") or "")}">{e(c["title"])}</a>',
             f"Achat « {e(c['outcome'])} » · +{fmt_usd(hit['added'])} depuis le dernier signalement"]
    if len(st) > SHOWN:
        old = st[:-SHOWN]
        lines.append(f"• {len(old)} mise(s) avant : {fmt_usd(sum(s['cash'] for s in old))}")
    for s in st[-SHOWN:]:
        lines.append(f"• {paris(s['first'], '%d/%m %H:%M')} : {fmt_usd(s['cash'])} à {s['cash'] / s['shares']:.1%}"
                     if s["shares"] else f"• {paris(s['first'], '%d/%m %H:%M')} : {fmt_usd(s['cash'])}")
    lines += [f"Gain si ça tombe : +{fmt_usd(shares - hit['total'])}",
              f"Repéré le {paris(c['first_ts'], '%d/%m')} avec {c['score']}/100 · "
              f'<a href="https://polymarket.com/profile/{e(c["wallet"])}">{e(c.get("name") or c["wallet"][:10])}</a>',
              "ℹ️ Pour info : remettre ne veut pas dire savoir."]
    return "\n".join(lines)


def check(seen: dict, now: int, candidates: list[dict], alerted: set[str] = frozenset(), fetch=None,
          market_of=None) -> list[tuple[str, str]]:
    """(clé, message) pour chaque compte qui a remis depuis le dernier passage. Met à jour seen.
    alerted : paris déjà annoncés par une alerte « pari suspect » dans ce scan (pas de doublon)."""
    fetch = fetch or (lambda w: pm._rows(pm.get(pm.DATA, "/v2/activity", {"user": w, "limit": 1000}, retries=2)))
    market_of = market_of or pm.market_by_condition
    todo = tracked(candidates, now)

    def read(w):
        try:
            return w, fetch(w), None
        except Exception as e:
            return w, None, e

    with ThreadPoolExecutor(FETCHERS) as pool:
        read_all = {w: (res, err) for w, res, err in pool.map(read, sorted({c["wallet"] for c in todo.values()}))}
    failed = [err for _, err in read_all.values() if err]
    if failed:
        print(f"::warning title=Remises KO::{len(failed)}/{len(read_all)} compte(s) illisible(s) : "
              f"{type(failed[0]).__name__}: {failed[0]}"[:300])
    out = []
    for key, c in todo.items():
        k, (res, _) = "rebuy:" + key, read_all[c["wallet"]]
        mem = seen.get(k)
        if res is None or res[1]:  # illisible, ou devenu très actif (plus de 1 000 opérations) : on garde la mémoire
            if mem:
                mem["ts"] = now
            continue
        new, hit = step(c, res[0], mem, now)
        if hit and key not in alerted:
            try:
                market = market_of(c["condition_id"])
            except Exception as e:
                print(f"::warning title=Remise KO::{c['title'][:60]} : {type(e).__name__}: {e}"[:300])
                continue  # on réessaiera au prochain scan
            if market and ending_soon(market, now):  # introuvable = marché clos
                out.append((k, message(c, hit)))
        seen[k] = {**new, "ts": now}
    return out
