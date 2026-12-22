"""Date de lancement du token Variational dans une annonce (« $VAR launches on December 29 »).

Très strict, parce que l'achat automatique en dépend : le token (ou son TGE), un verbe de lancement et la date doivent
se suivre, avec seulement des mots de liaison connus entre eux. « Register before December 27 to receive $VAR at TGE »
ne donne donc aucune date.
"""
from __future__ import annotations

import datetime as dt
import re
from zoneinfo import ZoneInfo

_MONTHS = ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"]
_DAYS = ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"]
_MON = (r"(?:jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|june?|july?|aug(?:ust)?|sept?(?:ember)?|oct(?:ober)?"
        r"|nov(?:ember)?|dec(?:ember)?)\b\.?")
_DAY = r"(?:mon|tues|wednes|thurs|fri|satur|sun)day"
_YEAR = r"(?:,?\s+20\d\d\b)?"
DATE = (rf"(?:20\d\d-\d\d-\d\d\b|{_MON}\s+\d{{1,2}}(?:st|nd|rd|th)?\b(?!:){_YEAR}|\b\d{{1,2}}(?:st|nd|rd|th)?\s+(?:of\s+)?{_MON}{_YEAR}"
        rf"|\b\d{{1,2}}/\d{{1,2}}(?:/(?:20)?\d\d)?\b|\b(?:today|tonight|tomorrow)\b|\b(?:next\s+)?{_DAY}\b(?!,?\s+(?:the\s+)?(?:{_MON}|\d))"
        rf"|\bnext\s+(?:week|month|year)\b|\bQ[1-4]\s+20\d\d\b|\b{_MON}(?:\s+20\d\d\b)?|\b2027\b)")
SUBJECT = (r"(?:\$?\bVAR\b(?:\s+(?:governance\s+)?token)?|\bvariational(?:['’]s)?\s+(?:governance\s+)?token|\b(?:our|the)\s+token"
           r"|\bTGE\b|\btoken\s+generation\s+event\b)")
VERB = (r"\b(?:launch|launches|launching|launched|live|TGE|trading|tradable|tradeable|claimable|claims?|available|distributed"
        r"|listed|drops|arrives|opens?|begins?|starts?|scheduled|set|coming|released|happening|happens)\b")
_LINK = (r"(?:\s|[:,–—()\-]|['’]s\b|\b(?:will|is|are|to|be|been|has|token|generation|event|officially|publicly|finally|going|goes|go"
         r"|airdrop|genesis|distribution|the|and|now|confirmed|date|take|takes|taking|place|occur|for|on|at|in|this|coming|by|from"
         r"|arc|omni|arbitrum|ethereum|mainnet|utc|et|est|am|pm|\d{1,2}:\d\d|\d{1,2}(?=\s*(?:am|pm))"
         rf"|{_DAY}(?=,)|live|trading|launch|launches|launching)\b|{VERB})")
_AFTER = re.compile(rf"(?P<s>{SUBJECT}){_LINK}{{1,24}}?(?P<d>{DATE})", re.I)
_BEFORE = re.compile(rf"(?P<d>{DATE})\s*(?:[,:–—\-]|\bis\s+(?:when|the\s+day)\b)?\s*(?:the\s+|our\s+)?(?P<s>{SUBJECT}){_LINK}{{0,12}}?{VERB}", re.I)
_CUTOFF = re.compile(r"\b(?:before|until|till|by|after|since|through|from)\s+(?:the\s+)?$", re.I)
_HEDGE = re.compile(r"\b(?:expect\w*|target\w*|aim\w*|tentativ\w*|might|could|hop(?:e|ing)|plan(?:s|ned|ning)?|rumou?r\w*|if|unless"
                    r"|earliest|pending|subject\s+to|around|approximately|delay\w*|postpon\w*|scam\w*|fake|beware|not)\b|n['’]t\b|\bmay\b(?!\s+\d)", re.I)
_OFF = re.compile(r"Listing ≠ endorsement|\bperps?\b|\btestnet\b", re.I)


def parse(raw: str, today: dt.date) -> tuple[dt.date, bool] | None:
    """(jour, sûr). « next week », « January » → jour approché, pas sûr."""
    s = raw.lower().strip()
    if s in ("today", "tonight"):
        return today, True
    if s == "tomorrow":
        return today + dt.timedelta(days=1), True
    if s.startswith("next") or s in _DAYS:
        name = s.split()[-1]
        if name in _DAYS:
            ahead = (_DAYS.index(name) - today.weekday()) % 7
            return today + dt.timedelta(days=ahead), not s.startswith("next")
        return today + dt.timedelta(days={"week": 7, "month": 31, "year": 365}[name]), False
    try:
        if re.match(r"20\d\d-", s):
            return dt.date.fromisoformat(s), True
        if s == "2027":
            return dt.date(2027, 1, 1), False
        q = re.match(r"q([1-4])\s+(20\d\d)", s)
        if q:
            return dt.date(int(q[2]), int(q[1]) * 3 - 2, 1), False
        year = re.search(r"\b20\d\d\b", s)
        if "/" in s:
            a, b = (int(x) for x in s.split("/")[:2])
            month, day = (b, a) if a > 12 else (a, b)
        else:
            month = next(i + 1 for i, m in enumerate(_MONTHS) if re.search(rf"\b{m}", s))
            num = re.search(r"\b(\d{1,2})(?:st|nd|rd|th)?\b", s)
            day = int(num[1]) if num else 0
        y = int(year[0]) if year else today.year + (1 if month < today.month - 6 else 0)
        return dt.date(y, month, day or 1), bool(day)
    except (ValueError, StopIteration):
        return None


def find(text: str, ts: int) -> list[tuple[dt.date, bool, str]]:
    """Dates de lancement annoncées dans un message publié à `ts` : [(jour, sûr, phrase)]."""
    today = dt.datetime.fromtimestamp(ts, ZoneInfo("America/New_York")).date()
    other = re.search(r"\$(?!VAR\b)[A-Za-z]{2,10}\b", text)
    ours = re.search(r"\bVAR\b|Variational|\bTGE\b|token generation event", text)
    text = re.sub(r"\b([A-Z][a-z]{2})\.(?=\s+\d)", r"\1", text)  # « Dec. 29 » : pas une fin de phrase
    out = []
    for phrase in re.split(r"(?<=[.!?])\s+|\n+", text):
        if phrase.rstrip().endswith("?") or _OFF.search(phrase):
            continue
        for rx in (_AFTER, _BEFORE):
            m = rx.search(phrase)
            if not m:
                continue
            subject = m["s"]
            if other and "VAR" not in subject and "ariational" not in subject:
                continue  # « $ABC TGE is December 29 »
            if re.match(r"(?:our|the)\s+token$", subject, re.I) and not ours:
                continue
            if "VAR" not in subject and re.match(r"\$?var\b", subject, re.I):
                continue  # « var » du code, pas le token
            if rx is _BEFORE and _CUTOFF.search(phrase[:m.start("d")]):
                continue
            got = parse(m["d"], today)
            if got and (got[1] or got[0] >= today):  # « Q4 2026 », « in December » : déjà connu, n'apprend rien
                out.append((got[0], got[1] and not _HEDGE.search(phrase), phrase.strip()))
                break
    return out
