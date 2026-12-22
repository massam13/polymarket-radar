"""Lecture du compte X officiel de Variational par l'API officielle de X (payante à l'usage, ~0,005 $ par post lu).

Il faut un « Bearer Token » (compte développeur de Tim), rangé dans le trousseau par scripts/x_setup.sh et passé dans
l'environnement (X_BEARER_TOKEN). Sans lui, la source est simplement ignorée. Seuls les nouveaux posts sont demandés
(since_id) : une lecture sans nouveau post ne renvoie rien, donc n'est pas facturée. Les réponses à d'autres comptes sont
écartées, les fils (réponses à soi-même) gardés.
"""
from __future__ import annotations

import datetime as dt
import json
import os
import urllib.error
import urllib.parse
import urllib.request

USER = "variational_io"
API = "https://api.x.com/2"


def configured() -> bool:
    return bool(os.environ.get("X_BEARER_TOKEN", "").strip())


def _get(path: str, params: dict | None = None) -> dict:
    url = f"{API}{path}" + ("?" + urllib.parse.urlencode(params) if params else "")
    req = urllib.request.Request(url, headers={"Authorization": "Bearer " + os.environ["X_BEARER_TOKEN"].strip(),
                                               "User-Agent": "radar"})
    with urllib.request.urlopen(req, timeout=10) as r:
        return json.loads(r.read().decode())


def _ts(created: str) -> int:
    return int(dt.datetime.fromisoformat(created.replace("Z", "+00:00").replace(".000", "")).timestamp())


def new_posts(x: dict, now: int, get=_get) -> tuple[list[tuple[int, str]], str | None]:
    """([(publié à, texte)], message d'alerte ou None). `x` : état gardé d'un passage à l'autre."""
    if now < x.get("retry", 0):
        return [], None
    try:
        if not x.get("uid"):
            x["uid"] = get(f"/users/by/username/{USER}")["data"]["id"]
        params = {"max_results": 5 if not x.get("since") else 100, "exclude": "retweets",
                  "tweet.fields": "created_at,note_tweet,in_reply_to_user_id"}
        if x.get("since"):
            params["since_id"] = x["since"]
        rows = get(f"/users/{x['uid']}/tweets", params).get("data") or []
    except Exception as e:
        code = e.code if isinstance(e, urllib.error.HTTPError) else 0
        x["retry"] = now + (900 if code in (400, 401, 402, 403) else 60 if code == 429 else 0)
        print(f"::warning title=X KO::{type(e).__name__} {code or e}"[:200], flush=True)
        x["fails"] = x.get("fails", 0) + 1
        if not x.get("down") and (code in (401, 402, 403) or x["fails"] >= 15):
            x["down"] = True
            cause = {401: "clé refusée", 402: "plus de crédit", 403: "accès refusé"}.get(code, f"erreur {code}" if code else "injoignable")
            return [], (f"⚠️ <b>Lecture de X en panne</b> ({cause}). L'achat Variational continue avec Telegram et la feuille "
                        "de route. Le bot réessaie tout seul.")
        return [], None
    x["fails"], x["ok"] = 0, True
    note = "✅ Lecture de X rétablie." if x.pop("down", None) else None
    first = not x.get("since")
    if rows:
        x["since"] = max((r["id"] for r in rows), key=int)
    if first:
        return [], note  # premier passage : on part de maintenant
    keep = [r for r in rows if r.get("in_reply_to_user_id") in (None, x["uid"])]
    return [(_ts(r["created_at"]), (r.get("note_tweet") or {}).get("text") or r["text"])
            for r in sorted(keep, key=lambda r: int(r["id"]))], note
