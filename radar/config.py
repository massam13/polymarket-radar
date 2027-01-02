"""Seuils du radar. Tout est surchargeable par variable d'environnement (ex. RADAR_MIN_SCORE=70)."""
from __future__ import annotations

import os


def _num(name: str, default: float) -> float:
    raw = os.environ.get(f"RADAR_{name}")
    return float(raw) if raw not in (None, "") else default


# --- Collecte ---
LOOKBACK_MIN = int(_num("LOOKBACK_MIN", 60))       # fenêtre relue à chaque passage (chevauchement voulu, dédoublonné)
MIN_TRADE_CASH = _num("MIN_TRADE_CASH", 0)         # pas de seuil par ordre : on regroupe d'abord (achats fractionnés)
MAX_WALLET_LOOKUPS = int(_num("MAX_WALLET_LOOKUPS", 40))
MAX_MARKET_LOOKUPS = int(_num("MAX_MARKET_LOOKUPS", 120))
MAX_TAG_LOOKUPS = int(_num("MAX_TAG_LOOKUPS", 400))  # thèmes d'événements récupérés par scan
MAKER_MIN_CASH = _num("MAKER_MIN_CASH", 25)       # ordres « maker » relus sur Polygon si un maker a pu miser ≥ 25 $
MAKER_MAX_TX = int(_num("MAKER_MAX_TX", 3000))     # transactions relues au plus par scan (100 par requête, ~0,5 s)

# --- Pièges de règlement (radar/traps.py) ---
TRAPS_ENABLED = _num("TRAPS_ENABLED", 0) > 0   # coupé le 04/12 à la demande de Tim (TRAPS_ENABLED=1 pour relancer)
TRAP_HIGH = _num("TRAP_HIGH", 0.85)                # « Oui » au-dessus : le public croit l'événement acquis
TRAP_ALERT_NEW = _num("TRAP_ALERT_NEW", 0) > 0      # 1 : alerter aussi dès la création (bruyant)

# --- Comptes surveillés (radar/watch.py, watchlist.json) ---
WATCH_ENABLED = _num("WATCH_ENABLED", 0) > 0  # alertes 👁 « Compte surveillé » coupées le 19/12 à la demande de Tim (1 pour relancer)

# --- Veille de sites (radar/sitewatch.py) ---
SITEWATCH_ENABLED = _num("SITEWATCH_ENABLED", 0) > 0  # doc et app Variational, coupé le 30/12 à la demande de Tim (1 pour relancer)

# --- Paris suspects ---
MIN_GROUP_CASH = _num("MIN_GROUP_CASH", 1000)      # mise cumulée minimale d'un compte sur une issue
MAX_PRICE = _num("MAX_PRICE", 0.35)                # au-delà, l'issue n'est plus « improbable »
MIN_PRICE = _num("MIN_PRICE", 0.01)                # en dessous, le marché est déjà joué : billet de loterie, pas un pari informé
MIN_SCORE = _num("MIN_SCORE", 60)                  # seuil d'alerte (0-100)
HEDGE_RATIO = _num("HEDGE_RATIO", 0.5)            # achète aussi l'issue opposée (≥ 50 % des parts) dans l'heure : pas un pari
REALERT_FACTOR = _num("REALERT_FACTOR", 2.0)       # ré-alerte si la mise a été multipliée par 2 depuis
LOG_MIN_SCORE = _num("LOG_MIN_SCORE", 30)          # paris notés à partir de 30 gardés dans state/candidates.jsonl
CONTEXT_MIN_SCORE = _num("CONTEXT_MIN_SCORE", 45)  # au-dessus, on regarde la cote d'avant et les autres acheteurs

# --- Comptes surveillés (watchlist.json) : chaque achat ou vente est envoyé, quel que soit le score ---
WATCH_MIN_CASH = _num("WATCH_MIN_CASH", 50)        # en dessous, on ignore (poussière, arrondis)

# --- Rapport horaire (paris notés sous le seuil d'alerte, avec ce qui leur a manqué) ---
# « Il a remis » : comptes récents déjà repérés qui remettent sur la même issue
REBUY_ENABLED = _num("REBUY_ENABLED", 1) > 0
REBUY_DAYS = _num("REBUY_DAYS", 30)              # durée du suivi après le repérage
REBUY_MIN_SCORE = _num("REBUY_MIN_SCORE", 45)
REBUY_MAX_AGE = _num("REBUY_MAX_AGE", 30)        # âge du compte (jours) quand il a été repéré
REBUY_MAX_MARKETS = _num("REBUY_MAX_MARKETS", 5)
REBUY_MIN_CASH = _num("REBUY_MIN_CASH", 500)     # $ remis depuis le dernier signalement
REBUY_FACTOR = _num("REBUY_FACTOR", 2)           # …et total au moins doublé
REBUY_MAX_SOLD = _num("REBUY_MAX_SOLD", 0.1)     # part revendue, ou misée sur l'issue opposée, tolérée
REBUY_MAX_END = _num("REBUY_MAX_END", 45)        # le marché finit dans moins de … jours
REPORT_EVERY_MIN = _num("REPORT_EVERY_MIN", 60)    # 0 pour couper le rapport
REPORT_EMPTY = _num("REPORT_EMPTY", 0) > 0         # 1 pour envoyer aussi « rien à signaler » en journée
REPORT_FIRST_HOUR = int(_num("REPORT_FIRST_HOUR", 8))   # heure de Paris : rapport de nuit à 8 h…
REPORT_LAST_HOUR = int(_num("REPORT_LAST_HOUR", 23))    # …dernier rapport horaire à 23 h, rien entre les deux
REPORT_MAX_REASONS = int(_num("REPORT_MAX_REASONS", 3))  # raisons d'écartement affichées par pari

# --- Cote avant le pari (un initié achète avant que le marché bouge) ---
RUNUP_HOURS = _num("RUNUP_HOURS", 24)
RUNUP_STRONG = (0.05, 1.5, -15)    # +5 pts et x1,5 en 24 h avant le 1er achat : -15
RUNUP_MILD = (0.03, 1.25, -7)      # +3 pts et x1,25 : -7
STABLE_PTS = _num("STABLE_PTS", 5)  # cote stable avant le pari : +5
# La cote est relevée toutes les heures : on compare aussi le dernier relevé au prix payé, pour voir une chute de la dernière heure
CRASH = (0.05, 1.5)                # -5 pts et divisée par 1,5 : pas de bonus « cote stable »
DISCOUNT_MIN_BEFORE = _num("DISCOUNT_MIN_BEFORE", 0.5)  # favori juste avant, payé une fraction puis remonté : bradé, pas improbable
DISCOUNT_WAIT_MIN = _num("DISCOUNT_WAIT_MIN", 25)  # …et on lui laisse ce temps pour remonter avant d'alerter (fenêtre relue : 60 min)
CRASH_COUNT = (0.10, 2.0)          # élection, dernières 24 h : -10 pts et divisée par 2 = le dépouillement va contre l'issue…
CRASH_COUNT_PTS = _num("CRASH_COUNT_PTS", -40)  # …et le pari parie contre le comptage : -40
# Hors élections, pas de malus : des initiés achètent aussi une issue qui vient de chuter avant l'échéance (grâce de Jim Biden)

# --- Élections : le résultat n'est connu de personne avant le vote, un « initié » au sens strict est peu probable ---
ELECTION_PTS = _num("ELECTION_PTS", -10)           # malus sur les marchés « qui gagne l'élection »…
ELECTION_LAST_HOURS = _num("ELECTION_LAST_HOURS", 24)  # …sauf dans les 24 h avant la fin du marché (soir du vote, dépouillement)

# --- Autres comptes neufs sur la même issue ---
CROWD_HOURS = _num("CROWD_HOURS", 24)
CROWD_MIN_CASH = _num("CROWD_MIN_CASH", 500)
CROWD_NEW_DAYS = _num("CROWD_NEW_DAYS", 14)
CROWD_MAX_PROFILES = int(_num("CROWD_MAX_PROFILES", 6))  # comptes examinés par pari
# Testé sur 20 affaires : autant de comptes neufs sur les marchés populaires (Fed, élections) que chez les initiés.
# Affiché dans l'alerte, mais 0 point par défaut. RADAR_CROWD_PTS=10 pour le réactiver.
CROWD_PTS = _num("CROWD_PTS", 0)

# --- Mouvements de marché ---
MOVES_ENABLED = _num("MOVES_ENABLED", 1) > 0      # RADAR_MOVES_ENABLED=0 pour couper ces alertes
MOVE_MIN_1H = _num("MOVE_MIN_1H", 0.20)            # +20 points de proba en 1 h
MOVE_MIN_VOL24 = _num("MOVE_MIN_VOL24", 100000)    # sur un marché qui a au moins 100 k$ de volume 24 h
MOVE_MIN_HOURS_TO_END = _num("MOVE_MIN_HOURS_TO_END", 24)  # écarte les marchés « du jour » (événements en direct)
MOVE_DEDUP_HOURS = _num("MOVE_DEDUP_HOURS", 6)

# --- Sujets d'actualité : ce qu'on écarte ---
EXCLUDED_TAGS = {
    "sports", "nba", "nfl", "nhl", "mlb", "soccer", "football", "tennis", "golf", "ufc", "mma",
    "f1", "formula-1", "cricket", "boxing", "esports", "games", "ncaa", "basketball", "baseball",
    "hockey", "crypto-prices", "up-or-down", "weather", "temperature", "mentions", "tweet-markets",
}
EXCLUDED_TITLE_PATTERNS = [
    r"\bvariational\b",                     # plus rien sur Variational (Tim, 30/12)
    r"\bup or down\b",
    r"\bvs\.?\s",
    r"\bo/u\b",
    r"\bspread\b",
    r"highest temperature",
    r"\b(bitcoin|ethereum|btc|eth|solana|sol|xrp|doge|dogecoin)\b.*\b(above|below|reach|hit|dip|price)\b",
    r"\bprice of (bitcoin|ethereum|solana|xrp)\b",
    r"# ?of (tweets|posts)",
    r"\bwill .* say\b",
    r"\bwin on \d{4}-\d{2}-\d{2}\b",      # matchs du jour (« Will FC Porto win on 2026-11-24? »)
    r"\bAND Will\b",                        # combinés de paris sportifs
    r"\b(end in a draw|both teams to score|total (goals|points))\b",
    r"\bexact score\b",
    r"\b(halftime|first half|second half|1st half|2nd half|to qualify|clean sheet|anytime goalscorer)\b",
    r"\b\d+\s*-\s*\d+\b.*\?$",              # « … 0 - 0 Aston Villa FC? »
    r"\b(FC|SK|CF|AFC)\b.*\b(win|beat|score|draw)\b",
]
# Préfixes de slug des événements sportifs (ucl-gal-ast-2026-11-24, nba-lal-bos-…, epl-…)
EXCLUDED_SLUG_PATTERN = (
    r"^(ucl|uel|uecl|epl|lal|laliga|bun|bundesliga|sea|serie-?a|fl1|ligue-?1|mls|nba|wnba|nfl|nhl|mlb|ncaa[a-z]*|cbb|cfb|"
    r"atp|wta|ufc|f1|ipl|cs2|lol|dota2?|val|copa|wc|fifa|afc|caf|kbo|npb|csl|tur|ere|por|sco|bra|arg|mex)-"
    r"|^[a-z0-9]{2,6}-[a-z0-9]{2,4}-[a-z0-9]{2,4}-\d{4}-\d{2}-\d{2}"   # ligue-équipe-équipe-date
)

# --- Regroupement par sujet (plusieurs marchés sur le même thème = un seul sujet) ---
GENERIC_TAGS = {
    "politics", "geopolitics", "world", "us-politics", "trump", "trump-presidency", "elections", "global-elections",
    "economy", "business", "finance", "tech", "technology", "crypto", "middle-east", "featured", "breaking-news",
    "news", "all", "recurring", "culture", "pop-culture", "science", "ai", "latin-america", "europe", "asia", "usa",
    "us-news", "world-affairs", "foreign-policy", "military", "war", "international", "companies", "earnings",
    "courts", "legal", "white-house", "congress", "midterms", "2026", "2027", "2028",
}
THEME_STOPWORDS = {
    "will", "the", "before", "after", "end", "yes", "which", "who", "what", "when", "how", "does", "next", "new",
    "january", "february", "march", "april", "may", "june", "july", "august", "september", "october", "november",
    "december", "monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday",
    "trump", "donald", "biden", "u.s", "us", "usa", "united", "states", "america", "american", "president",
    "presidential", "election", "government", "house", "senate", "congress", "war", "republican", "democrat",
    "democratic", "party", "announced", "announce", "out", "invade", "forces", "between", "above", "below",
}
