"""Achat automatique « Variational token d'ici le 31/12 » dès l'annonce officielle du lancement (demandé le 20/12).

Sources (sites officiels, lisibles sans compte) : la feuille de route de la doc (case « Launch of the $VAR token »
cochée), le canal Telegram d'annonces (copie automatique des annonces Discord) et, si Tim a rangé une clé, le compte X
officiel (xfeed.py). Une annonce compte si elle dit que le token est disponible MAINTENANT (« is live »…) ou si elle
donne une date de lancement ferme AVANT le 31/12 (launchdate.py, demandé le 22/12). Le 31 même, une date incertaine ou
une date plus tardive : simple alerte.

Garde-fous :
- uniquement sur le Mac qui passe les ordres, avec SON interrupteur à lui (fichier SNIPE_LIVE, /achat_on), séparé
  du réel de la copie à 1 $ (COPY_LIVE, /reel_on) : sinon, simple alerte Telegram ;
- avant la fin du marché (31/12 23:59 heure de New York) et tant que le marché accepte des ordres ;
- au plus MAX_SPEND $ en un seul ordre « au marché », jamais au-dessus de MAX_PRICE ;
- mise ramenée au solde du compte s'il y a moins de MAX_SPEND $ (moins FEE_MARGIN pour les frais) ;
- une seule fois : l'achat fait (ou tenté), le déclencheur se désarme. Seule exception, le solde insuffisant :
  rien n'a été acheté, donc il reste armé et réessaie (utile si Tim recharge le compte).
"""
from __future__ import annotations

import datetime as dt
import html
import json
import math
import re
import time

from . import polymarket as pm
from . import launchdate, sitewatch, xfeed

SLUG = "will-variational-launch-a-token-by-december-31-2026-577-621"
LINK = "https://polymarket.com/event/will-variational-launch-a-token-in-2025"
LAST_DAY = dt.date(2026, 12, 30)  # dernière date annoncée qui déclenche l'achat (« avant le 31/12 »)
DEADLINE = 1798779540        # 31/12/2026 23:59 heure de New York (UTC−5) = 01/01/2027 04:59 UTC
MAX_SPEND = 50.0             # $ au plus (choix de Tim, 20/12)
MAX_PRICE = 0.92             # on n'achète pas au-dessus (choix de Tim, 20/12)
MIN_SPEND = 1.0              # $ : ordre minimum de Polymarket
FEE_MARGIN = 0.01            # part du solde gardée pour les frais quand on mise tout le solde
EVERY = 20                   # s entre deux regards
ROADMAP = f"{sitewatch.DOCS}/getting-started/roadmap.md"
TELEGRAM = "https://t.me/s/variational_io"

TOKEN = re.compile(r"\$VAR\b|\bVAR token\b|\bVariational token\b|\btoken\b", re.I)
LIVE = re.compile(r"\b(is|are)\s+(now\s+)?live\b|\bnow\s+live\b|\blive\s+now\b|\bhas\s+(officially\s+)?launched\b"
                  r"|\bclaims?\s+(is|are)\s+(now\s+)?(open|live)\b|\bnow\s+(open|claimable|trading)\b"
                  r"|\btrading\s+(is\s+)?(now\s+)?(open|live)\b|\bTGE\s+(is\s+)?(live|today|now)\b|\bclaim\s+(your|now)\b", re.I)
FUTURE = re.compile(r"\b(coming\s+soon|soon|upcoming|will\s+(launch|go\s+live|be\s+(live|available|launched|claimable))"
                    r"|launching|goes\s+live\s+on|scheduled|tomorrow|next\s+week|january|jan\.?\s*\d+|february|q1|2027)\b",
                    re.I)


NOT_IT = re.compile(r"Listing ≠ endorsement|\bperps?\b|\bswap on\b|Terms and Conditions|points program|registration"
                    r"|\bchecker\b|\beligibility\b|\btokenomics\b|\btestnet\b|\bscam|\bphishing\b|\bfake\b", re.I)

# Phrase nette : le token (ou son TGE, ses claims) est le sujet, collé au verbe. « VAR » en majuscules, avec ou sans $.
_WHAT = (r"(?:\$?\bVAR\b(?:\s+[Tt]oken)?|\b[Vv]ariational(?:['’]s)?\s+[Tt]oken)(?:\s+(?:TGE|[Cc]laims?))?"
         r"|\b(?:[Vv]ariational(?:['’]s)?\s+)?TGE")
CLEAR = re.compile(rf"(?:{_WHAT})\s+(?:(?:is|are)\s+(?:now\s+|officially\s+|finally\s+)*(?:live|open|claimable|tradable|tradeable|trading|here)"
                   r"|now\s+(?:live|open|claimable|trading)|has\s+(?:now\s+|officially\s+|finally\s+)*(?:launched|started|begun))\b")
UNSURE_BEFORE = re.compile(r"\b(?:once|when|whenever|if|until|till|before|after|as\s+soon\s+as|whether|by\s+the\s+time)\s+(?:the\s+|our\s+)?$", re.I)
UNSURE_AFTER = re.compile(r"^\W*(?:(?:on|in|from|starting|by|as\s+of)\s+)?(?:the\s+)?(?:soon|tomorrow|next|testnet|q[1-4]\b|20\d\d|\d{1,2}(?:st|nd|rd|th)?\s"
                          r"|(?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\.?\s+\d|january|february)", re.I)


def clear_sentence(sentence: str) -> bool:
    """« $VAR is now live », « VAR TGE has started »… sans condition (« once… ») ni date juste après."""
    if sentence.rstrip().endswith("?") or re.search(r"\bscam|\bphishing\b|\bfake\b|\bbeware\b", sentence, re.I):
        return False
    return any(not UNSURE_BEFORE.search(sentence[:m.start()]) and not UNSURE_AFTER.search(sentence[m.end():])
               for m in CLEAR.finditer(sentence))


def announces_launch(text: str) -> bool:
    """Annonce d'un token disponible maintenant (et pas d'une date à venir, ni une cotation, ni les CGU de l'airdrop)."""
    # 1. une phrase nette suffit, même si le reste du message parle de février 2027 ou d'une suite « soon »
    if re.search(r"\bVAR\b|Variational", text) and any(clear_sentence(p) for p in re.split(r"(?<=[.!?])\s+|\n+", text)):
        return True
    # 2. sinon, faisceau d'indices sur tout le message (questions écartées), sans condition ni date à venir
    text = " ".join(p for p in re.split(r"(?<=[.!?])\s+|\n+", text) if not p.rstrip().endswith("?"))
    if any(UNSURE_BEFORE.search(text[:m.start()]) for m in CLEAR.finditer(text)):
        return False
    return bool(TOKEN.search(text) and re.search(r"\bVAR\b|Variational", text) and LIVE.search(text)
                and not FUTURE.search(text) and not NOT_IT.search(text))


def roadmap_done(text: str) -> bool:
    """Case « Launch of the $VAR token » cochée sur la feuille de route."""
    return any(done and "launch" in item.lower() and ("$var" in item.lower() or "token" in item.lower())
               for item, done in sitewatch.snap_checklist(text).items())


def read_post(s: dict, text: str, ts: int, src: str) -> str | None:
    """Raison d'acheter donnée par ce message, ou None. Une date qui ne suffit pas part en simple alerte (s["notes"])."""
    quote = f"{src} : « {text[:300]} »"
    if announces_launch(text):
        return quote
    late = None
    for day, sure, phrase in launchdate.find(text, ts):
        if day < dt.datetime.fromtimestamp(ts, dt.timezone.utc).date() - dt.timedelta(days=1):
            continue
        if sure and day <= LAST_DAY:
            return f"lancement annoncé pour le {day:%d/%m} · {src} : « {phrase[:300]} »"
        why = ("date pas ferme" if not sure else "le 31/12 même : trop juste, au moindre retard c'est perdu" if day.year == 2026
               else "après le 31/12")
        late = f"{day:%d/%m/%Y} environ ({why})" if not sure else f"{day:%d/%m/%Y} ({why})"
    if late and late not in s.setdefault("dates", []):
        s["dates"].append(late)
        s.setdefault("notes", []).append(f"🗓 <b>Variational : date de lancement évoquée</b> : {html.escape(late)}. <b>Pas d'achat automatique.</b>\n"
                                         f"{html.escape(quote)}\n<a href=\"{LINK}\">Marché</a>")
    return None


def detect(st: dict, fetch=sitewatch.fetch_text, now: int | None = None, xget=None) -> str | None:
    """Raison du déclenchement, ou None. Le premier passage enregistre les annonces existantes sans déclencher."""
    s = st.setdefault("snipe", {})
    now = int(time.time()) if now is None else now
    why = None
    if xfeed.configured():  # la plus rapide, donc en premier
        try:
            posts, note = xfeed.new_posts(s.setdefault("x", {}), now, **({"get": xget} if xget else {}))
            if note:
                s.setdefault("notes", []).append(note)
            for ts, text in posts:
                why = why or read_post(s, text, ts, "compte X officiel")
        except Exception as e:
            print(f"::warning title=Achat Variational KO::X : {type(e).__name__}: {e}"[:300], flush=True)
        if why:
            return why
    try:
        if roadmap_done(fetch(ROADMAP)):
            why = "feuille de route : « Launch of the $VAR token » cochée"
    except Exception as e:
        print(f"::warning title=Achat Variational KO::feuille de route : {type(e).__name__}: {e}"[:300], flush=True)
    try:
        posts = sitewatch.snap_telegram(fetch(TELEGRAM), limit=4000)
        known = set(s.get("posts", []))
        if "posts" in s:  # annonces nouvelles seulement
            for pid in sorted(set(posts) - known, key=int):
                why = why or read_post(s, posts[pid], now, "annonce officielle")
        s["posts"] = sorted(known | set(posts), key=int)[-200:]
    except Exception as e:
        print(f"::warning title=Achat Variational KO::annonces : {type(e).__name__}: {e}"[:300], flush=True)
    return why


def market(get=pm.get) -> dict | None:
    rows = get(pm.GAMMA, "/markets", {"slug": SLUG}) or []
    return rows[0] if rows else None


def yes_token(m: dict) -> str:
    outcomes, tokens = json.loads(m["outcomes"]), json.loads(m["clobTokenIds"])
    return tokens[[o.lower() for o in outcomes].index("yes")]


def stake(cash: float | None) -> float:
    """Mise en $ : MAX_SPEND, ou le solde moins les frais s'il est plus petit. Solde illisible (None) → MAX_SPEND."""
    if cash is None:
        return MAX_SPEND
    return min(MAX_SPEND, math.floor(cash * (1 - FEE_MARGIN) * 100) / 100)


def low_cash(s: dict, head: str, detail: str) -> list[str]:
    """Solde insuffisant : reste armé, un seul message."""
    s.pop("done", None)
    if s.get("low_cash"):
        return []
    s["low_cash"] = True
    return [head + f"\n⚠️ <b>Pas acheté : solde insuffisant</b> ({html.escape(detail)[:150]}). "
                   "Le bot reste armé : recharge le compte et il réessaie tout seul."]


def check(now: int, st: dict, trader=None, fetch=sitewatch.fetch_text, get=pm.get, parse=None,
          xget=None) -> list[str]:
    """Un regard : messages Telegram à envoyer. trader=None (achat réel coupé) → alerte seulement, sans achat."""
    s = st.setdefault("snipe", {})
    if s.get("done") or now > DEADLINE or now - s.get("last", 0) < EVERY:
        return []
    s["last"] = now
    why = s.get("why") or detect(st, fetch, now, xget)  # retenu : une annonce n'est « nouvelle » qu'une fois
    notes = s.pop("notes", [])
    if not why:
        return notes
    s["why"] = why
    head = f"🎯 <b>Variational : annonce du lancement détectée</b>\n{html.escape(why)}\n<a href=\"{LINK}\">Marché</a>"
    m = market(get)
    if not m or m.get("closed") or m.get("acceptingOrders") is False:
        s["done"] = True
        return [head + "\nMarché fermé : pas d'achat."]
    if trader is None:  # achat réel coupé : on prévient, et on réessaie si Tim l'active (le déclencheur reste armé)
        if not s.get("warned"):
            s["warned"] = True
            return [head + f"\n⚪ Achat réel coupé : <b>pas d'achat</b>. Envoie /achat_on pour que le bot achète "
                           f"(au plus {MAX_SPEND:.0f} $, jamais au-dessus de {MAX_PRICE:.0%})."]
        return []
    try:
        cash = trader.cash()
    except Exception as e:  # solde illisible : on tente la mise pleine plutôt que de rater l'annonce
        print(f"::warning title=Achat Variational::solde illisible : {type(e).__name__}: {e}"[:300], flush=True)
        cash = None
    amount = stake(cash)
    if amount < MIN_SPEND:
        return low_cash(s, head, f"{cash:.2f} $ sur le compte")
    s["done"] = True  # une seule tentative, même si elle échoue
    from .copytrade import parse_fill
    parse = parse or parse_fill
    try:
        shares, spent = parse(trader.order(yes_token(m), "BUY", amount, MAX_PRICE, max_amount=MAX_SPEND), "BUY")
    except Exception as e:
        if "not enough balance" in str(e).lower():  # refus net du CLOB : rien n'est parti
            return low_cash(s, head, f"mise de {amount:.2f} $ refusée")
        return [head + f"\n⚠️ Achat refusé : {html.escape(str(e))[:200]}"]
    s["bought"] = {"ts": now, "shares": shares, "spent": spent, "why": why}
    if shares <= 0:
        return [head + f"\nRien d'acheté : plus rien à vendre sous {MAX_PRICE:.0%}."]
    return [head + f"\n✅ <b>Acheté « Yes »</b> : {spent:.2f} $ pour {shares:.2f} parts (prix moyen {spent / shares:.1%}),"
                   f" gain si Yes : +{shares - spent:.2f} $"]


def status(st: dict, live: bool = False) -> str:
    """Ligne pour /etat."""
    s = st.get("snipe", {})
    if s.get("bought"):
        b = s["bought"]
        return f"🎯 Achat Variational : fait ({b['spent']:.2f} $ pour {b['shares']:.2f} parts)"
    if s.get("done"):
        return "🎯 Achat Variational : désarmé (déjà tenté)"
    sw = "🟢 réel ACTIVÉ (/achat_off pour couper)" if live else "⚪ réel coupé : alerte seulement (/achat_on)"
    xs = s.get("x", {})
    x = ("\n   Sources : Telegram, feuille de route, " + ("X en panne ⚠️" if xs.get("down") else "X lu ✅" if xs.get("ok") else "X pas encore lu")
         if xfeed.configured() else "\n   Sources : Telegram, feuille de route (X pas configuré)")
    return f"🎯 Achat Variational : armé ({MAX_SPEND:.0f} $ max ou le solde, jusqu'à {MAX_PRICE:.0%}, avant le 31/12) · {sw}{x}"
