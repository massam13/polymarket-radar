"""Copie des paris de quelques comptes (au départ Parkan312, 0xA2770432, 0x77266604 ; liste modifiable depuis les
tableaux, voir radar/follow.py et radar/scout.py), en continu sur le Mac.

Service launchd à part (scripts/install_local_watch.sh) : `python -m radar.copytrade --loop` regarde leurs comptes
toutes les POLL secondes et copie chaque ordre dès qu'il apparaît dans l'API publique (quelques secondes après lui).

Deux carnets tenus en parallèle :
- « sim » (toujours) : ce qu'on aurait fait, au vrai prix du carnet d'ordres à l'instant de la copie ;
- « réel » (seulement si Tim l'active) : de vrais ordres Polymarket, 1 $ maximum par mise.

Règles (les mêmes pour les deux carnets) :
- chaque achat d'au moins LEADER_MIN_CASH est copié, renforts compris, s'il est entre MIN_PRICE et MAX_PRICE ;
- à l'achat, on ne paie pas plus que son prix + SLIPPAGE ; à la vente, on ne vend pas sous son prix − SLIPPAGE.
  Si le carnet ne le permet pas, la vente reste en attente et on réessaie jusqu'à y arriver ou jusqu'à la fin du marché ;
- quand il vend une issue qu'on détient, on vend tout ;
- rien si le match a déjà commencé, si le marché n'accepte plus d'ordres, ou si son ordre a plus de MAX_LAG secondes ;
- au plus MAX_DAY $ engagés par jour (heure de Paris) en réel ;
- au plus MAX_MARKET $ par marché (tous comptes confondus), pour qu'un pari renforcé 13 fois ne coûte pas 13 $ ;
- jamais les marchés crypto de 5 ou 15 min (« Bitcoin Up or Down »…) : gagnés à la seconde, perdus en copie.

Mode réel : il faut le fichier COPY_LIVE dans le dossier d'état (créé par Tim, jamais par le programme),
la clé du portefeuille dans le trousseau (lue par scripts/local_watch.sh) et la bibliothèque py-clob-client.
Arrêt d'urgence : un fichier STOP dans le dossier d'état met toute copie en pause (sim et réel).
"""
from __future__ import annotations

import datetime as dt
import html
import json
import math
import os
import re
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from . import control, dashboard, follow, notify, scout, tgcontrol
from . import polymarket as pm
from .report import local

LEADERS = follow.DEFAULT  # comptes d'origine ; la liste en cours est dans leaders.json (current_leaders)
STAKE = 1.0            # $ par copie
HARD_MAX = 1.0         # plafond absolu par ordre réel, vérifié juste avant l'envoi (≈ 0,95 €)
MAX_DAY = 20.0         # $ engagés au plus par jour en réel
LEADER_MIN_CASH = 10.0 # on ignore ses ordres plus petits
MIN_PRICE, MAX_PRICE = 0.20, 0.70
MAX_MARKET = 3.0       # $ engagés au plus sur un même marché, renforts compris (décidé le 20/12)
SHORT_CRYPTO = re.compile(r"-updown-(5m|15m)-\d+$")  # slugs des marchés crypto 5 / 15 min
SHORT_TITLE = re.compile(r"Up or Down - .*\d{1,2}:\d{2}[AP]M-\d{1,2}:\d{2}[AP]M")  # « … 11:20AM-11:25AM ET »
SLIPPAGE = 0.03        # écart de prix toléré avec lui, à l'achat comme à la vente
MAX_LAG = 90           # s : au-delà, son ordre est trop vieux pour être copié (Mac en veille, coupure…)
POLL = 5               # s entre deux regards sur ses comptes
TG_POLL = 5            # s entre deux lectures des commandes Telegram (/etat, /reel_on, /reel_off)
FETCHERS = 6           # comptes lus en même temps
LOOKBACK = 120         # s : on relit un peu en arrière (l'API publie parfois un ordre avec retard)
RETRY_SELL = 20        # s entre deux essais d'une vente en attente
SUMMARY_HOUR = 21      # bilan quotidien sur Telegram, heure de Paris
CLOB = "https://clob.polymarket.com"

STATE_DIR = Path(os.environ.get("RADAR_LOCAL_STATE", "~/Library/Application Support/polymarket-radar")).expanduser()
STATE = STATE_DIR / "copy_state.json"
LIVE_FLAG = STATE_DIR / "COPY_LIVE"
STOP_FLAG = STATE_DIR / "STOP"
LEADERS_FILE = STATE_DIR / "leaders.json"
SCOUT_FILE = STATE_DIR / "scout.json"


def current_leaders() -> dict[str, str]:
    return follow.load(LEADERS_FILE)


# ---------- état ----------

def load_state(path: Path | None = None) -> dict:
    try:
        st = json.loads((path or STATE).read_text())
    except (OSError, ValueError):
        st = {}
    st.pop("copied", None)  # ancienne règle « une seule copie par issue »
    st.setdefault("last", {})
    st.setdefault("fills", {})                  # ordres déjà vus : identifiant -> ts
    st.setdefault("books", {"sim": {"open": {}, "closed": []}, "live": {"open": {}, "closed": []}})
    st.setdefault("day", {})
    st.setdefault("log", [])
    st.setdefault("stats", {})
    st["stats"].setdefault("skips", {})          # raison -> nombre d'ordres non copiés
    st["stats"].setdefault("lags", [])           # [ts, compte, secondes entre son ordre et notre copie]
    st["stats"].setdefault("live_skips", {})     # réel seulement : plafond du jour, ordre refusé…
    st["stats"].setdefault("live_lags", [])
    if not st.get("relus_nets"):  # une fois : efface les traces des vieux ordres réécrits en boucle (corrigé le 30/12/2026)
        st["relus_nets"] = True
        for k in ("ordre trop ancien", "prix hors 20–70¢", "mise trop petite"):  # compteurs gonflés par la boucle
            st["stats"]["skips"].pop(k, None)
        seen, log = set(), []
        for x in st["log"]:
            what = x.split(") : ", 1)[-1] if " ignoré (" in x else None  # même ordre, quelle que soit l'heure
            if what is None or what not in seen:
                log.append(x)
            seen.add(what)
        st["log"] = log
    return st


def save_state(st: dict, path: Path | None = None) -> None:
    path = path or STATE
    path.parent.mkdir(parents=True, exist_ok=True)
    st["log"] = st["log"][-300:]
    st["stats"]["lags"] = st["stats"]["lags"][-1000:]
    st["stats"]["live_lags"] = st["stats"]["live_lags"][-1000:]
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(st, indent=1, sort_keys=True, ensure_ascii=False) + "\n")
    tmp.replace(path)


def note(st: dict, now: int, text: str) -> None:
    st["log"].append(f"{local(now):%d/%m %H:%M:%S} {text}")
    print(f"{local(now):%d/%m %H:%M:%S} [copie] {text}", flush=True)


# ---------- lecture des marchés ----------

def fill_id(a: dict) -> str:
    return "|".join(str(a.get(k, "")) for k in ("transaction_hash", "token_id", "side", "size", "price", "timestamp"))


def group(acts: list[dict]) -> list[dict]:
    """Ordres regroupés par issue (token) et sens : les petits remplissages d'un même ordre ensemble."""
    out: dict[tuple, dict] = {}
    for a in acts:
        ts = pm._ts(a.get("timestamp"))
        token = str(a.get("token_id") or a.get("asset") or "")
        side = str(a.get("side", "")).upper()
        g = out.setdefault((token, side), {"token": token, "side": side, "cid": a.get("condition_id", ""),
                                           "outcome": a.get("outcome", ""), "title": a.get("title", ""),
                                           "event_slug": a.get("event_slug", ""), "cash": 0.0, "shares": 0.0,
                                           "first": ts, "last": ts})
        g["cash"] += float(a.get("usdc_size") or 0)
        g["shares"] += float(a.get("size") or 0)
        g["first"], g["last"] = min(g["first"], ts), max(g["last"], ts)
    for g in out.values():
        g["price"] = g["cash"] / g["shares"] if g["shares"] else 0.0
    return sorted(out.values(), key=lambda g: g["first"])


_MARKETS: dict[str, tuple[float, dict]] = {}


def market_info(cid: str) -> dict:
    hit = _MARKETS.get(cid)
    if hit and time.time() - hit[0] < 300:
        return hit[1]
    rows = pm.get(pm.GAMMA, "/markets", {"condition_ids": cid}) or pm.get(pm.GAMMA, "/markets", {"condition_ids": cid, "closed": "true"})
    m = rows[0] if rows else {}
    _MARKETS[cid] = (time.time(), m)
    return m


def started(m: dict, now: int) -> bool:
    raw = (m.get("gameStartTime") or "").strip()
    if not raw:
        return False
    s = raw.replace(" ", "T").replace("Z", "+00:00")
    if re.search(r"[+-]\d\d$", s):
        s += ":00"  # « 2026-12-18 03:15:00+00 » (Gamma) → « +00:00 »
    try:
        t = dt.datetime.fromisoformat(s)
    except ValueError:
        return False
    if t.tzinfo is None:
        t = t.replace(tzinfo=dt.timezone.utc)
    return t.timestamp() <= now


def book(token: str) -> dict:
    return pm.get(CLOB, "/book", {"token_id": token}) or {}


def fill_buy(asks: list[dict], dollars: float, cap: float) -> tuple[float, float]:
    """(parts, $ dépensés) en achetant pour `dollars` au mieux, sans dépasser le prix cap."""
    shares = spent = 0.0
    for lvl in sorted(asks, key=lambda x: float(x["price"])):
        p, s = float(lvl["price"]), float(lvl["size"])
        if p > cap + 1e-9 or spent >= dollars - 1e-9:
            break
        take = min(s, (dollars - spent) / p)
        shares, spent = shares + take, spent + take * p
    return shares, spent


def fill_sell(bids: list[dict], shares: float, floor: float) -> tuple[float, float]:
    """(parts vendues, $ reçus) en vendant `shares` au mieux, sans descendre sous floor."""
    sold = got = 0.0
    for lvl in sorted(bids, key=lambda x: -float(x["price"])):
        p, s = float(lvl["price"]), float(lvl["size"])
        if p < floor - 1e-9 or sold >= shares - 1e-9:
            break
        take = min(s, shares - sold)
        sold, got = sold + take, got + take * p
    return sold, got


# ---------- ordres réels ----------

class LiveTrader:
    """Passe les ordres via polymarket-client (SDK officiel Polymarket, CLOB V2). Clé lue dans l'environnement."""

    def __init__(self):
        from polymarket import SecureClient  # absente → ImportError, le réel reste coupé
        key, funder = os.environ.get("POLY_PRIVATE_KEY", ""), os.environ.get("POLY_FUNDER", "")
        if not key or not funder:
            raise RuntimeError("clé ou adresse du portefeuille absente du trousseau")
        self.client = SecureClient.create(private_key=key, wallet=funder)

    def cash(self) -> float:
        """Espèces disponibles sur le compte, en $."""
        return self.client.get_balance_allowance(asset_type="COLLATERAL").balance / 1e6

    def order(self, token: str, side: str, amount: float, price: float, max_amount: float = HARD_MAX) -> dict:
        """Ordre « au marché » avec prix limite : achat de `amount` $ (frais compris) ou vente de `amount` parts, FAK.
        max_amount : plafond de l'achat, jamais plus que HARD_MAX."""
        cap = min(max_amount, HARD_MAX)
        if side == "BUY" and amount > cap + 1e-9:
            raise RuntimeError(f"mise {amount} $ au-dessus du plafond de {cap} $")
        if side == "BUY":
            amount = round(amount, 2)
            r = self.client.place_market_order(asset_id=token, side="BUY", amount=str(amount), max_spend=str(amount),
                                               max_price=str(round(price, 3)), order_type="FAK")
        else:
            amount = math.floor(amount * 100) / 100  # jamais plus de parts qu'on n'en a
            r = self.client.place_market_order(asset_id=token, side="SELL", shares=str(amount),
                                               min_price=str(round(price, 3)), order_type="FAK")
        if not getattr(r, "ok", False):
            return {"success": False, "errorMsg": f"{getattr(r, 'code', '')} {getattr(r, 'message', '')}".strip() or "refusé"}
        return {"success": True, "status": r.status, "makingAmount": str(r.making_amount), "takingAmount": str(r.taking_amount)}


def parse_fill(resp: dict, side: str) -> tuple[float, float]:
    """(parts, $) réellement échangés d'après la réponse du CLOB."""
    if not resp or resp.get("success") is False or resp.get("errorMsg"):
        raise RuntimeError(str(resp.get("errorMsg") or resp)[:200])
    making, taking = float(resp.get("makingAmount") or 0), float(resp.get("takingAmount") or 0)
    return (taking, making) if side == "BUY" else (making, taking)


# ---------- copie ----------

def day_key(now: int) -> str:
    return local(now).date().isoformat()


def live_spent_today(st: dict, now: int) -> float:
    return float(st["day"].get(day_key(now), {}).get("live_spent", 0.0))


MY_EVERY = 30  # s entre deux regards sur ton propre portefeuille


def my_trades(now: int, st: dict, wallet: str, fetch=None) -> list[str]:
    """Tes propres achats et ventes sur Polymarket (pas ceux du bot) : un message Telegram par ordre."""
    fetch = fetch or (lambda w: pm._rows(pm.get(pm.DATA, "/v2/activity", {"user": w, "limit": 50}))[0])
    mine = st.setdefault("mine", {})
    acts = [a for a in fetch(wallet) if str(a.get("type", "")).upper() == "TRADE"]
    seen = set(mine.get("ids", []))
    last = mine.get("last")
    fresh = [a for a in acts if fill_id(a) not in seen and (last is None or pm._ts(a.get("timestamp")) > last - 600)]
    mine["ids"] = [fill_id(a) for a in acts]  # les 50 dernières suffisent : l'API les rend des plus récentes aux plus anciennes
    mine["last"] = max([pm._ts(a.get("timestamp")) for a in acts] + [last or 0, now if last is None else 0])
    if last is None:
        return []  # premier passage : on part de maintenant
    bot = st.get("bot_orders", [])
    msgs = []
    for mv in group(fresh):
        # ordre passé par le bot (déjà annoncé par 🤖) : même issue, petite mise, moins de 5 min d'écart
        if mv["cash"] <= STAKE * 1.6 and any(t == mv["token"] and abs(ts - mv["last"]) < 300 for t, ts in bot):
            continue
        verb = "Achat" if mv["side"] == "BUY" else "Vente"
        msgs.append(f"👤 <b>Ton ordre · {verb}</b> « {html.escape(mv['outcome'])} » {mv['cash']:.2f} $ à {mv['price']:.0%} "
                    f"({mv['shares']:.2f} parts)\n{link(mv['event_slug'], mv['title'])}")
    return msgs


def mark_bot(st: dict, token: str, now: int) -> None:
    """Retient les ordres réels du bot (30 min) pour ne pas les annoncer une 2e fois comme les tiens."""
    st["bot_orders"] = [o for o in st.get("bot_orders", []) if o[1] > now - 1800] + [[token, now]]


def link(slug: str, title: str) -> str:
    return f'<a href="https://polymarket.com/event/{html.escape(slug)}">{html.escape(title)}</a>'


def fetch_all(fetch, wallets) -> list:
    """Ordres de chaque compte, FETCHERS à la fois : pas de limite de comptes suivis, sans allonger le tour. Erreur → l'exception."""
    def one(w):
        try:
            return fetch(w)
        except Exception as e:
            return e
    with ThreadPoolExecutor(FETCHERS) as ex:
        return list(ex.map(one, wallets))


def check(now: int, st: dict, fetch=None, get_market=None, get_book=None, trader=None, leaders=None) -> list[str]:
    """Un passage : copie ses nouveaux ordres, réessaie les ventes en attente. Renvoie les messages Telegram."""
    fetch = fetch or (lambda w: pm._rows(pm.get(pm.DATA, "/v2/activity", {"user": w, "limit": 50}))[0])
    get_market, get_book = get_market or market_info, get_book or book
    msgs: list[str] = []
    leaders = current_leaders() if leaders is None else leaders
    reread, failed = set(), False  # ordres encore dans la fenêtre relue ; un compte illisible à ce passage
    for (wallet, name), acts in zip(leaders.items(), fetch_all(fetch, leaders)):
        if isinstance(acts, Exception):
            print(f"::warning title=Copie KO::{name} : {type(acts).__name__}: {acts}"[:300], flush=True)
            failed = True
            continue
        acts = [a for a in acts if str(a.get("type", "")).upper() == "TRADE"]
        last = st["last"].get(wallet)
        fresh = [a for a in acts if fill_id(a) not in st["fills"]
                 and (last is None or pm._ts(a.get("timestamp")) > last - LOOKBACK)]
        for a in fresh:
            st["fills"][fill_id(a)] = pm._ts(a.get("timestamp"))
        st["last"][wallet] = max([pm._ts(a.get("timestamp")) for a in acts] + [last or 0, now if last is None else 0])
        reread |= {fill_id(a) for a in acts if pm._ts(a.get("timestamp")) > st["last"][wallet] - LOOKBACK}
        if last is None:
            continue  # premier passage : on part de maintenant
        for mv in group(fresh):
            try:
                if mv["side"] == "BUY":
                    msgs += copy_buy(now, st, wallet, name, mv, get_market, get_book, trader)
                elif mv["side"] == "SELL":
                    msgs += copy_sell(now, st, wallet, name, mv, get_book, trader)
            except Exception as e:
                note(st, now, f"{name} · {mv['title'][:50]} : erreur {type(e).__name__}: {e}"[:300])
    msgs += retry_sells(now, st, get_book, trader)
    # On oublie un ordre après 24 h, sauf s'il est encore relu (compte inactif) : sinon il redeviendrait « nouveau » à chaque passage.
    if not failed:
        st["fills"] = {k: v for k, v in st["fills"].items() if v > now - 86400 or k in reread}
    return msgs


def short_crypto(mv: dict) -> bool:
    """Marché crypto de 5 ou 15 min (slug btc-updown-5m-…, ou titre avec une plage horaire à la minute)."""
    return bool(SHORT_CRYPTO.search(mv.get("event_slug") or "") or SHORT_CRYPTO.search(mv.get("slug") or "")
                or SHORT_TITLE.search(mv.get("title") or ""))


def market_spent(book_open: dict, cid: str) -> float:
    """$ déjà engagés sur ce marché dans un carnet (positions ouvertes, tous comptes confondus)."""
    return sum(p["cost"] for p in book_open.values() if p.get("cid") == cid)


def copy_buy(now, st, wallet, name, mv, get_market, get_book, trader) -> list[str]:
    key = f"{wallet}|{mv['token']}"
    what = f"{name} achète « {mv['outcome']} » {mv['cash']:.0f} $ à {mv['price']:.0%} · {mv['title'][:60]}"
    reason = None
    if mv["cash"] < LEADER_MIN_CASH:
        reason = "mise trop petite"
    elif not MIN_PRICE <= mv["price"] <= MAX_PRICE:
        reason = "prix hors 20–70¢"
    elif now - mv["last"] > MAX_LAG:
        reason = f"ordre vu {now - mv['last']} s après"
    elif short_crypto(mv):
        reason = "crypto 5/15 min"
    elif market_spent(st["books"]["sim"]["open"], mv["cid"]) + STAKE > MAX_MARKET + 1e-9:
        reason = f"déjà {MAX_MARKET:.0f} $ sur ce marché"
    if reason is None:
        m = get_market(mv["cid"])
        if not m or m.get("closed") or m.get("acceptingOrders") is False:
            reason = "marché fermé"
        elif started(m, now):
            reason = "match déjà commencé"
    if reason:
        note(st, now, f"ignoré ({reason}) : {what}")
        skip(st, reason)
        return []
    cap = round(mv["price"] + SLIPPAGE, 3)
    shares, spent = fill_buy(get_book(mv["token"]).get("asks", []), STAKE, cap)
    if spent < STAKE * 0.5:
        note(st, now, f"ignoré (plus rien sous {cap:.0%}) : {what}")
        skip(st, "trop cher dans le carnet")
        return []
    st["stats"]["lags"].append([now, name, now - mv["last"]])
    base = {"wallet": wallet, "leader": name, "token": mv["token"], "cid": mv["cid"], "outcome": mv["outcome"],
            "title": mv["title"], "event_slug": mv["event_slug"], "shares": 0.0, "cost": 0.0, "buys": 0, "ts": now}
    add(st["books"]["sim"]["open"], key, base, shares, spent, mv["price"])
    note(st, now, f"sim : achat {spent:.2f} $ à {spent / shares:.1%} ← {what} (vu {now - mv['last']} s après)")
    if trader is None:
        return []
    if live_spent_today(st, now) + STAKE > MAX_DAY + 1e-9:
        note(st, now, f"réel : plafond du jour atteint ({MAX_DAY:.0f} $), pas d'ordre")
        live_skip(st, "plafond du jour atteint")
        return []
    if market_spent(st["books"]["live"]["open"], mv["cid"]) + STAKE > MAX_MARKET + 1e-9:
        note(st, now, f"réel : déjà {MAX_MARKET:.0f} $ sur ce marché, pas d'ordre")
        live_skip(st, f"déjà {MAX_MARKET:.0f} $ sur ce marché")
        return []
    try:
        lshares, lspent = parse_fill(trader.order(mv["token"], "BUY", STAKE, cap), "BUY")
    except Exception as e:
        note(st, now, f"réel : ordre refusé ({e})")
        live_skip(st, "ordre refusé par Polymarket")
        return [f"🤖 ⚠️ <b>Ordre refusé</b> : copie de {html.escape(name)} sur {link(mv['event_slug'], mv['title'])}\n{html.escape(str(e))[:200]}"]
    if lshares <= 0:
        note(st, now, "réel : rien d'exécuté (carnet trop cher)")
        live_skip(st, "rien d'exécuté (carnet trop cher)")
        return []
    d = st["day"].setdefault(day_key(now), {})
    d["live_spent"] = round(d.get("live_spent", 0.0) + lspent, 4)
    add(st["books"]["live"]["open"], key, base, lshares, lspent, mv["price"])
    mark_bot(st, mv["token"], now)
    note(st, now, f"réel : achat {lspent:.2f} $ ({lshares:.2f} parts)")
    st["stats"]["live_lags"].append([now, name, now - mv["last"]])
    return [f"🤖 <b>Copie de {html.escape(name)}</b> : achat « {html.escape(mv['outcome'])} » {lspent:.2f} $ à {lspent / lshares:.0%}"
            f" (lui : {mv['cash']:.0f} $ à {mv['price']:.0%}, vu {now - mv['last']} s après)\n{link(mv['event_slug'], mv['title'])}"]


def skip(st: dict, reason: str) -> None:
    key = "ordre trop ancien" if reason.startswith("ordre vu") else reason
    st["stats"]["skips"][key] = st["stats"]["skips"].get(key, 0) + 1


def live_skip(st: dict, reason: str) -> None:
    st["stats"]["live_skips"][reason] = st["stats"]["live_skips"].get(reason, 0) + 1


def add(book_open: dict, key: str, base: dict, shares: float, cost: float, leader_price: float) -> None:
    """Ajoute un achat à la position (renfort compris). Un nouvel achat de sa part annule une vente en attente."""
    pos = book_open.setdefault(key, dict(base))
    pos["shares"] += shares
    pos["cost"] += cost
    pos["buys"] = pos.get("buys", 0) + 1
    pos["leader_price"] = round(leader_price, 4)
    pos.pop("sell_floor", None)
    pos.pop("sell_tried", None)


def sell(now, st, book_name, key, floor, get_book, trader, why) -> list[str]:
    """Essaie de vendre toute la position sans descendre sous floor. Ce qui reste est mis en attente."""
    pos = st["books"][book_name]["open"].get(key)
    if not pos:
        return []
    if book_name == "sim":
        sold, got = fill_sell(get_book(pos["token"]).get("bids", []), pos["shares"], floor)
    else:
        if trader is None:
            return []
        try:
            sold, got = parse_fill(trader.order(pos["token"], "SELL", pos["shares"], floor), "SELL")
        except Exception as e:
            sold, got = 0.0, 0.0
            if not pos.get("sell_floor"):
                note(st, now, f"réel : vente refusée ({e})")
                pos["sell_floor"], pos["sell_tried"] = floor, now
                return [f"🤖 ⚠️ <b>Vente refusée</b>, nouvel essai toutes les {RETRY_SELL} s : "
                        f"{link(pos['event_slug'], pos['title'])}\n{html.escape(str(e))[:200]}"]
    if sold <= 1e-9:
        if not pos.get("sell_floor"):
            note(st, now, f"{book_name} : vente en attente, rien à {floor:.0%} ou plus · {pos['title'][:50]}")
        pos["sell_floor"], pos["sell_tried"] = floor, now
        return []
    part = min(1.0, sold / pos["shares"])
    cost = pos["cost"] * part
    if book_name == "live":
        mark_bot(st, pos["token"], now)
    st["books"][book_name]["closed"].append(dict(pos, shares=sold, cost=cost, proceeds=got, pnl=got - cost,
                                                 closed_ts=now, how="vendu"))
    if part >= 0.999:
        del st["books"][book_name]["open"][key]
    else:
        pos["shares"] -= sold
        pos["cost"] -= cost
        pos["sell_floor"], pos["sell_tried"] = floor, now
    note(st, now, f"{book_name} : vente {sold:.2f} parts à {got / sold:.1%} pour {got:.2f} $ ({got - cost:+.2f} $) ← {why}")
    if book_name == "live":
        return [f"🤖 <b>Vente</b> ({html.escape(why)}) : {got:.2f} $ ({got - cost:+.2f} $)"
                + (" · le reste est en attente" if part < 0.999 else "") + f"\n{link(pos['event_slug'], pos['title'])}"]
    return []


def copy_sell(now, st, wallet, name, mv, get_book, trader) -> list[str]:
    key = f"{wallet}|{mv['token']}"
    floor = max(0.01, round(mv["price"] - SLIPPAGE, 3))
    why = f"{name} vend à {mv['price']:.0%}"
    return sell(now, st, "sim", key, floor, get_book, trader, why) + sell(now, st, "live", key, floor, get_book, trader, why)


def retry_sells(now, st, get_book, trader) -> list[str]:
    msgs = []
    for b in ("sim", "live"):
        for key, pos in list(st["books"][b]["open"].items()):
            if pos.get("sell_floor") and now - pos.get("sell_tried", 0) >= RETRY_SELL:
                try:
                    msgs += sell(now, st, b, key, pos["sell_floor"], get_book, trader, "vente en attente")
                except Exception as e:
                    print(f"::warning title=Copie KO::vente en attente : {type(e).__name__}: {e}"[:300], flush=True)
    return msgs


def settle(now: int, st: dict, get_markets=None) -> None:
    """Clôt les positions des marchés résolus (gain = parts × 1 $ si l'issue gagne)."""
    keys = {k: p for b in ("sim", "live") for k, p in st["books"][b]["open"].items()}
    if not keys:
        return
    cids = sorted({p["cid"] for p in keys.values()})
    if get_markets is None:
        def get_markets(ids):
            out = []
            for i in range(0, len(ids), 50):
                out += pm.get(pm.GAMMA, "/markets", {"condition_ids": ids[i:i + 50], "closed": "true", "limit": 100}) or []
            return out
    resolved = {}
    for m in get_markets(cids):
        try:
            prices = [float(x) for x in json.loads(m.get("outcomePrices") or "[]")]
            tokens = json.loads(m.get("clobTokenIds") or "[]")
        except ValueError:
            continue
        if m.get("closed") and prices and max(prices) >= 0.99:
            resolved.update({str(t): p for t, p in zip(tokens, prices)})
    for b in ("sim", "live"):
        for k, p in list(st["books"][b]["open"].items()):
            if p["token"] in resolved:
                got = p["shares"] * (1.0 if resolved[p["token"]] >= 0.99 else 0.0)
                st["books"][b]["closed"].append(dict(p, proceeds=got, pnl=got - p["cost"], closed_ts=now,
                                                     how="gagné" if got else "perdu"))
                del st["books"][b]["open"][k]
                note(st, now, f"{b} : résolu {'gagné' if got else 'perdu'} {got - p['cost']:+.2f} $ · {p['title'][:50]}")


def summary(st: dict, live: bool) -> str:
    lines = ["🤖 <b>Bilan de la copie</b>"]
    for b, label in (("sim", "Simulation"), ("live", "Réel")):
        if b == "live" and not live and not st["books"]["live"]["closed"] and not st["books"]["live"]["open"]:
            lines.append("Réel : pas activé")
            continue
        closed, opn = st["books"][b]["closed"], st["books"][b]["open"]
        pnl = sum(c["pnl"] for c in closed)
        wins = sum(1 for c in closed if c["pnl"] > 0)
        staked = sum(c["cost"] for c in closed)
        roi = f" ({pnl / staked:+.0%} des mises)" if staked else ""
        pending = sum(1 for p in opn.values() if p.get("sell_floor"))
        lines.append(f"{label} : {len(closed)} paris terminés, {wins} gagnants, résultat {pnl:+.2f} $"
                     f"{roi} · {len(opn)} en cours ({sum(p['cost'] for p in opn.values()):.2f} $ engagés)"
                     + (f", dont {pending} ventes en attente" if pending else ""))
        by = {}
        for c in closed:
            by.setdefault(c["leader"], []).append(c["pnl"])
        if by:
            lines.append("   " + " · ".join(f"{n} {sum(v):+.2f} $ ({len(v)})" for n, v in sorted(by.items())))
    return "\n".join(lines)


def tg_status(st: dict, now: int) -> str:
    """Réponse à /etat."""
    live = LIVE_FLAG.exists()
    head = ("🟢 Réel <b>ACTIVÉ</b>" if live else "⚪ Réel <b>coupé</b>") + (" · ⏸ PAUSE (fichier STOP)" if STOP_FLAG.exists() else "")
    head += f"\nMises réelles aujourd'hui : {live_spent_today(st, now):.2f} $ sur {MAX_DAY:.0f} $"
    head += "\nComptes copiés : " + html.escape(", ".join(current_leaders().values()))
    return head + "\n" + summary(st, live) + "\n" + tgcontrol.HELP


def step(now: int, st: dict, trader=None, live: bool = False) -> list[str]:
    """Un tour complet : copie, résolution (toutes les 10 min), bilan du soir."""
    msgs = check(now, st, trader=trader)
    if now - st.get("settled", 0) >= 600:
        try:
            settle(now, st)
            st["settled"] = now
        except Exception as e:
            print(f"::warning title=Copie KO::résolution : {type(e).__name__}: {e}"[:300], flush=True)
    day = st["day"].setdefault(day_key(now), {})
    if local(now).hour >= SUMMARY_HOUR and not day.get("summary"):
        day["summary"] = True
        msgs.append(summary(st, live))
    st["day"] = {k: v for k, v in st["day"].items() if k >= day_key(now - 14 * 86400)}
    return msgs


def run(now: int | None = None) -> list[str]:
    """Un seul tour (sans réel), pour essayer à la main."""
    now = now or int(time.time())
    if STOP_FLAG.exists():
        return []
    st = load_state()
    msgs = step(now, st)
    save_state(st)
    return msgs


ODDS: dict[str, float] = {}  # cote affichée par Polymarket de chaque issue détenue (remplie par marks)


def odds_of(m: dict, token: str) -> float | None:
    """Cote de l'issue `token` telle que Polymarket l'affiche (outcomePrices du marché)."""
    try:
        tokens = [str(t) for t in json.loads(m.get("clobTokenIds") or "[]")]
        prices = [float(x) for x in json.loads(m.get("outcomePrices") or "[]")]
        return prices[tokens.index(str(token))]
    except (ValueError, IndexError, TypeError):
        return None


def marks(st: dict, cache: dict, now: int, get_book=None, get_rows=None) -> dict:
    """Meilleur prix acheteur de chaque issue détenue (valeur de revente), rafraîchi toutes les 60 s.
    Met aussi à jour ODDS, la cote affichée de chacune."""
    get_book = get_book or book
    get_rows = get_rows or (lambda cid: pm.get(pm.GAMMA, "/markets", {"condition_ids": cid}) or [])
    cids = {p["token"]: p.get("cid") for b in ("sim", "live") for p in st["books"][b]["open"].values()}
    tokens = set(cids)
    for t in tokens:
        if now - cache.get(t, (0, None))[0] >= 60:
            try:
                bids = [float(x["price"]) for x in get_book(t).get("bids", [])]
                cache[t] = (now, max(bids) if bids else 0.0)
                rows = get_rows(cids[t]) if cids[t] else []
                ODDS[t] = odds_of(rows[0], t) if rows else None
            except Exception:
                pass
    return {t: v for t, (_, v) in cache.items() if t in tokens}


def write_dashboard(st: dict, now: int, live: bool, prices: dict, folder: Path | None = None) -> None:
    """Deux pages : tableau-simulation.html et tableau-reel.html."""
    folder = folder or STATE_DIR
    folder.mkdir(parents=True, exist_ok=True)
    settings = {"stake": STAKE, "max_day": MAX_DAY, "min_cash": LEADER_MIN_CASH, "min_price": MIN_PRICE,
                "max_price": MAX_PRICE, "slippage": SLIPPAGE, "max_lag": MAX_LAG, "max_market": MAX_MARKET, "poll": POLL, "leaders": current_leaders()}
    scouting = scout.load(SCOUT_FILE)
    for b, name in dashboard.FILES.items():
        path = folder / name
        tmp = path.with_suffix(".tmp")
        tmp.write_text(dashboard.render(st, now, book=b, live=live, stopped=STOP_FLAG.exists(), prices=prices,
                                        odds=ODDS, settings=settings, spent_today=live_spent_today(st, now),
                                        ui_token=control.token(folder), scouting=scouting), encoding="utf-8")
        tmp.replace(path)
    (folder / "tableau.html").unlink(missing_ok=True)  # ancienne page unique


def send_tableau(folder: Path, send=None) -> int:
    """/tableau : envoie les deux pages telles qu'elles sont (sans jeton ni bouton) dans le chat Telegram de Tim."""
    send = send or notify.send_document
    tok, n = control.token(folder), 0
    for name in (dashboard.FILES["sim"], dashboard.FILES["live"]):
        try:
            page = (folder / name).read_text(encoding="utf-8")
        except OSError:
            continue
        n += bool(send(name, dashboard.offline_copy(page, tok).encode("utf-8"),
                       "Simulation" if name == dashboard.FILES["sim"] else "Réel"))
    return n


def loop() -> int:
    """Tourne en continu (service launchd KeepAlive). Sort pour être relancé quand il faut relire le trousseau."""
    st, trader, written, cache, drawn, polled, scouted, watched = load_state(), None, "", {}, 0, 0, 0, 0
    my_wallet = os.environ.get("MY_WALLET", "").strip().lower()  # ton portefeuille Polymarket (adresse publique)
    control.serve(STATE_DIR, LIVE_FLAG, STOP_FLAG)  # tableaux + bouton sur http://127.0.0.1:8790
    print(f"{time.strftime('%d/%m %H:%M:%S')} [copie] démarrage, un regard toutes les {POLL} s", flush=True)
    if not control.remote(STATE_DIR) and os.environ.get("TELEGRAM_BOT_TOKEN"):
        try:
            tgcontrol.declare(os.environ["TELEGRAM_BOT_TOKEN"])
        except Exception as e:
            print(f"::warning title=Menu Telegram KO::{type(e).__name__}: {e}"[:300], flush=True)
        try:  # résultat d'une mise à jour lancée par /maj (le bot vient de redémarrer)
            res = control.last_update(STATE_DIR)
            msg = tgcontrol.report_update(res)
            if msg:
                notify.send(msg, as_html=True)
                (STATE_DIR / "update.json").write_text(json.dumps({**res, "notified": True}, ensure_ascii=False))
        except Exception as e:
            print(f"::warning title=Résultat de mise à jour KO::{type(e).__name__}: {e}"[:300], flush=True)
    while True:
        t0 = time.time()
        now = int(t0)
        live = LIVE_FLAG.exists()
        if live and control.remote(STATE_DIR):  # ce Mac pilote le serveur : jamais d'ordre lui-même
            LIVE_FLAG.unlink(missing_ok=True)
            live = False
        if now - scouted >= 600:  # repérage des comptes au même profil, en tâche de fond (toutes les 12 h)
            scouted = now
            sc, lead = scout.load(SCOUT_FILE), current_leaders()
            if (now - sc.get("ts", 0) >= scout.REFRESH or sc.get("v") != scout.VERSION
                    or set(lead) - set(sc.get("followed", {}))):
                scout.refresh_in_background(SCOUT_FILE, lead)
        if now - drawn >= 15:
            try:
                write_dashboard(st, now, live, marks(st, cache, now))
            except Exception as e:
                print(f"::warning title=Tableau KO::{type(e).__name__}: {e}"[:300], flush=True)
            drawn = now
        if not control.remote(STATE_DIR) and os.environ.get("TELEGRAM_BOT_TOKEN") and now - polled >= TG_POLL:
            polled = now
            try:  # commandes /etat /reel_on /reel_off ; sauvegarde immédiate pour ne jamais rejouer un message
                if tgcontrol.poll(now, st, os.environ["TELEGRAM_BOT_TOKEN"], os.environ.get("TELEGRAM_CHAT_ID", ""),
                                  status=lambda: tg_status(st, now), send=lambda t: notify.send(t, as_html=True),
                                  switch=lambda on: control.switch(on, LIVE_FLAG, STOP_FLAG),
                                  update=lambda: control.start_update(STATE_DIR, "tg"),
                                  tableau=lambda: send_tableau(STATE_DIR)):
                    save_state(st)
                    live = LIVE_FLAG.exists()
            except Exception as e:
                print(f"::warning title=Commandes Telegram KO::{type(e).__name__}: {e}"[:300], flush=True)
        if my_wallet and not control.remote(STATE_DIR) and now - watched >= MY_EVERY:
            watched = now
            try:  # tes propres ordres, un seul Mac prévient (celui qui passe les ordres)
                for text in my_trades(now, st, my_wallet):
                    notify.send(text, as_html=True)
            except Exception as e:
                print(f"::warning title=Tes ordres KO::{type(e).__name__}: {e}"[:300], flush=True)
        if STOP_FLAG.exists():
            time.sleep(POLL)
            continue
        if live and trader is None:
            if os.environ.get("COPY_KEYS_LOADED") != "1":
                print("[copie] mode réel demandé : redémarrage pour lire le trousseau", flush=True)
                return 0
            try:
                trader = LiveTrader()
                note(st, now, "réel : branché")
            except Exception as e:
                day = st["day"].setdefault(day_key(now), {})
                if not day.get("live_warned"):
                    day["live_warned"] = True
                    note(st, now, f"réel indisponible : {type(e).__name__}: {e}")
                    notify.send(f"🤖 ⚠️ <b>Copie en réel indisponible</b> : {html.escape(f'{type(e).__name__}: {e}')[:200]}\n"
                                "La simulation continue.", as_html=True)
        if not live:
            trader = None
        try:
            for text in step(now, st, trader=trader if live else None, live=live):
                notify.send(text, as_html=True)
        except Exception as e:
            print(f"::warning title=Copie KO::{type(e).__name__}: {e}"[:300], flush=True)
        dump = json.dumps(st, sort_keys=True)
        if dump != written:
            save_state(st)
            written = dump
        time.sleep(max(0.5, POLL - (time.time() - t0)))


def main() -> int:
    import argparse
    ap = argparse.ArgumentParser(description="Copie de paris : bilan, ou --loop pour tourner en continu")
    ap.add_argument("--loop", action="store_true", help="tourne en continu (lancé par launchd)")
    ap.add_argument("--journal", type=int, default=0, help="affiche aussi les N dernières lignes du journal")
    args = ap.parse_args()
    if args.loop:
        return loop()
    st = load_state()
    print(html.unescape(summary(st, LIVE_FLAG.exists()).replace("<b>", "").replace("</b>", "")))
    for b in ("sim", "live"):
        for p in st["books"][b]["open"].values():
            wait = f" · vente en attente (≥ {p['sell_floor']:.0%})" if p.get("sell_floor") else ""
            print(f"  [{b}] en cours : {p['leader']} · « {p['outcome']} » {p['cost']:.2f} $ ({p.get('buys', 1)} achats){wait} · {p['title'][:60]}")
    for line in st["log"][-args.journal:] if args.journal else []:
        print("  " + line)
    host = control.remote(STATE_DIR)
    print("Mode réel : " + (f"piloté sur le serveur {host} (ce Mac ne passe pas d'ordre)" if host else
                            "ACTIVÉ" if LIVE_FLAG.exists() else "coupé") + (" · PAUSE (fichier STOP)" if STOP_FLAG.exists() else ""))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
