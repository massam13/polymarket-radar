"""Pilotage du réel par Telegram, depuis n'importe où (portable, téléphone). Tourne dans le bot de copie du Mac
qui passe les ordres, jamais sur un Mac relié à un serveur (fichier REMOTE) : un seul Mac lit les messages.

Commandes, prises en compte SEULEMENT dans la conversation TELEGRAM_CHAT_ID (tout autre expéditeur est ignoré) :
  /etat       réel allumé ou coupé, mises du jour, bilan
  /reel_on    demande de répondre OUI dans les 2 minutes, puis lance
  /reel_off   coupe tout de suite
Les messages de plus de 5 minutes sont ignorés (Mac éteint puis rallumé : pas de vieille commande rejouée).
"""
from __future__ import annotations

import html
import json
import urllib.parse
import urllib.request

CONFIRM_WINDOW = 120
MAX_AGE = 300
HELP = ("🤖 Commandes : /etat · /reel_on (puis OUI) · /reel_off")


def fetch(token: str, offset: int) -> list[dict]:
    q = urllib.parse.urlencode({"offset": offset, "timeout": 0, "allowed_updates": json.dumps(["message"])})
    url = f"https://api.telegram.org/bot{urllib.parse.quote(token, safe=':')}/getUpdates?{q}"
    with urllib.request.urlopen(url, timeout=15) as r:
        return json.loads(r.read()).get("result", [])


def handle(text: str, now: int, tg: dict, status, switch) -> str | None:
    """Réponse (HTML Telegram) à un message de Tim, ou None s'il n'y a rien à répondre."""
    text = (text or "").strip()
    if text == "OUI":
        if now > tg.get("confirm_until", 0):
            return "Aucun lancement en attente : envoie d'abord /reel_on."
        tg["confirm_until"] = 0
        code, out = switch(True)
        if not out.get("ok"):
            return "⚠ Réel pas lancé : " + html.escape(str(out.get("error", "refusé")))
        return "✅ <b>Réel ACTIVÉ</b> sur le serveur. Le bot redémarre pour lire la clé (~15 s). Pour couper : /reel_off"
    if not text.startswith("/"):
        return None
    cmd = text.split()[0].split("@")[0].lower()
    if cmd in ("/etat", "/état", "/status"):
        return status()
    if cmd == "/reel_on":
        tg["confirm_until"] = now + CONFIRM_WINDOW
        return ("⚠ Copie en <b>RÉEL</b> : 1 $ par mise, 20 $ par jour au maximum, sur Parkan312, 0xA2770432 et 0x77266604.\n"
                "Réponds <b>OUI</b> (en majuscules) dans les 2 minutes pour lancer.")
    if cmd == "/reel_off":
        tg["confirm_until"] = 0
        switch(False)
        return "⏹ <b>Réel COUPÉ.</b> La simulation continue. Les paris déjà pris restent ouverts."
    return HELP


def poll(now: int, st: dict, token: str, chat: str, status, switch, send, get=fetch) -> bool:
    """Lit les nouveaux messages et y répond. Renvoie True si l'état a changé (à sauvegarder tout de suite)."""
    tg = st.setdefault("tg", {})
    ups = get(token, int(tg.get("offset", 0)))
    for u in ups:
        tg["offset"] = int(u.get("update_id", 0)) + 1
        m = u.get("message") or {}
        if str((m.get("chat") or {}).get("id")) != str(chat).strip() or now - int(m.get("date", 0)) > MAX_AGE:
            continue
        reply = handle(m.get("text", ""), now, tg, status, switch)
        if reply:
            send(reply)
    return bool(ups)
