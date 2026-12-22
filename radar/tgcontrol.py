"""Pilotage du réel par Telegram, depuis n'importe où (portable, téléphone). Tourne dans le bot de copie du Mac
qui passe les ordres, jamais sur un Mac relié à un serveur (fichier REMOTE) : un seul Mac lit les messages.

Commandes, prises en compte SEULEMENT dans la conversation TELEGRAM_CHAT_ID (tout autre expéditeur est ignoré) :
  /etat       réel allumé ou coupé, mises du jour, bilan
  /reel_on    demande de répondre OUI dans les 2 minutes, puis lance
  /reel_off   coupe tout de suite
  /maj        met le bot à jour depuis GitHub (tests d'abord), le résultat arrive après le redémarrage
  /aide       récapitulatif des commandes (aussi dans le menu « / » de Telegram, déclaré au démarrage)
Les messages de plus de 5 minutes sont ignorés (Mac éteint puis rallumé : pas de vieille commande rejouée).
"""
from __future__ import annotations

import html
import json
import urllib.parse
import urllib.request

CONFIRM_WINDOW = 120
MAX_AGE = 300
HELP = ("🤖 Commandes : /etat · /tableau · /reel_on (puis OUI) · /reel_off · /achat_on (puis ACHAT) · /achat_off · /maj · /aide")
COMMANDS = [("etat", "Réel allumé ou coupé, mises du jour, bilan"),
            ("tableau", "Recevoir le tableau de bord (simulation et réel)"),
            ("reel_on", "Lancer la copie en réel (confirmation OUI)"),
            ("reel_off", "Couper la copie en réel tout de suite"),
            ("achat_on", "Achat Variational en réel (confirmation ACHAT)"),
            ("achat_off", "Couper l'achat Variational en réel"),
            ("maj", "Mettre le bot à jour depuis GitHub"),
            ("aide", "Récapitulatif des commandes")]
AIDE = ("🤖 <b>Commandes du bot de copie</b>\n"
        "/etat : réel allumé ou coupé, mises du jour, bilan simulation et réel\n"
        "/tableau : recevoir le tableau de bord (simulation et réel) en fichiers, photo de l'instant\n"
        "/reel_on : lancer le réel, puis répondre <b>OUI</b> dans les 2 minutes\n"
        "/reel_off : couper le réel tout de suite (les paris déjà pris restent ouverts)\n"
        "/achat_on : achat Variational en réel (50 $ max à l'annonce du token ou d'une date avant le 31/12), puis répondre <b>ACHAT</b> dans les 2 minutes\n"
        "/achat_off : couper l'achat Variational en réel (il ne fera plus qu'alerter)\n"
        "/maj : mettre le bot à jour depuis GitHub (tests d'abord ; le réel reste comme il est)\n"
        "/aide : ce récapitulatif\n\n"
        "Règles du réel : 1 $ par mise, 20 $ par jour au maximum, copie des comptes cochés dans le tableau (liste dans /etat) "
        "(ordres de 10 $ et plus, cote entre 20 et 70 %, moins de 90 s de retard), achat au plus 3¢ au-dessus de leur prix, revente au plus 3¢ en dessous.\n"
        "Le serveur doit être allumé, avec le VPN.")


def declare(token: str) -> None:
    """Liste des commandes dans le menu « / » de Telegram."""
    url = f"https://api.telegram.org/bot{urllib.parse.quote(token, safe=':')}/setMyCommands"
    body = json.dumps({"commands": [{"command": c, "description": d} for c, d in COMMANDS]}).encode()
    urllib.request.urlopen(urllib.request.Request(url, data=body, headers={"Content-Type": "application/json"}),
                           timeout=15).read()


def fetch(token: str, offset: int) -> list[dict]:
    q = urllib.parse.urlencode({"offset": offset, "timeout": 0, "allowed_updates": json.dumps(["message"])})
    url = f"https://api.telegram.org/bot{urllib.parse.quote(token, safe=':')}/getUpdates?{q}"
    with urllib.request.urlopen(url, timeout=15) as r:
        return json.loads(r.read()).get("result", [])


def handle(text: str, now: int, tg: dict, status, switch, update=None, snipe_switch=None, tableau=None) -> str | None:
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
    if text == "ACHAT":
        if now > tg.get("snipe_confirm_until", 0) or snipe_switch is None:
            return "Aucune activation en attente : envoie d'abord /achat_on."
        tg["snipe_confirm_until"] = 0
        code, out = snipe_switch(True)
        if not out.get("ok"):
            return "⚠ Achat réel pas activé : " + html.escape(str(out.get("error", "refusé")))
        return ("✅ <b>Achat Variational en RÉEL ACTIVÉ</b> : à l'annonce du token ou d'une date avant le 31/12, le bot achète « Yes » (50 $ max, "
                "jusqu'à 92 %). La copie à 1 $ ne change pas. Le bot redémarre pour lire la clé (~15 s). Pour couper : /achat_off")
    if not text.startswith("/"):
        return None
    cmd = text.split()[0].split("@")[0].lower()
    if cmd in ("/etat", "/état", "/status"):
        return status()
    if cmd in ("/aide", "/help", "/start"):
        return AIDE
    if cmd in ("/tableau", "/tableaux", "/dashboard"):
        if tableau is None:
            return "Tableau indisponible sur ce Mac."
        n = tableau()
        return (f"📊 Tableau envoyé ({n} fichiers) : ouvre-les, ce sont des photos de maintenant. Retape /tableau pour rafraîchir."
                if n else "⚠ Tableau pas encore écrit, réessaie dans 15 s.")
    if cmd == "/reel_on":
        tg["confirm_until"] = now + CONFIRM_WINDOW
        return ("⚠ Copie en <b>RÉEL</b> : 1 $ par mise, 20 $ par jour au maximum, sur les comptes cochés dans le tableau.\n"
                "Réponds <b>OUI</b> (en majuscules) dans les 2 minutes pour lancer.")
    if cmd in ("/maj", "/update"):
        if update is None:
            return "Mise à jour à distance indisponible sur ce Mac."
        code, out = update()
        if not out.get("ok"):
            return "⚠ Mise à jour pas lancée : " + html.escape(str(out.get("error", "refusée")))
        return ("🔄 Mise à jour lancée : téléchargement, tests, puis redémarrage du bot (1 à 2 min). "
                "Le résultat arrive ici ensuite. Le réel reste comme il est.")
    if cmd == "/achat_on":
        if snipe_switch is None:
            return "Achat Variational indisponible sur ce Mac."
        tg["snipe_confirm_until"] = now + CONFIRM_WINDOW
        return ("⚠ Achat Variational en <b>RÉEL</b> : dès que l'équipe annonce le token, ou une date de lancement avant le 31/12, le bot achète "
                "« Yes » pour <b>50 $ maximum</b>, jamais au-dessus de 92 %, une seule fois. Indépendant de la copie à 1 $.\n"
                "Réponds <b>ACHAT</b> (en majuscules) dans les 2 minutes pour activer.")
    if cmd == "/achat_off":
        tg["snipe_confirm_until"] = 0
        if snipe_switch is not None:
            snipe_switch(False)
        return "⏹ <b>Achat Variational en réel COUPÉ.</b> Le bot préviendra seulement si le token est annoncé."
    if cmd == "/reel_off":
        tg["confirm_until"] = 0
        switch(False)
        return "⏹ <b>Réel COUPÉ.</b> La simulation continue. Les paris déjà pris restent ouverts."
    return HELP


def report_update(res: dict) -> str | None:
    """Message du résultat d'une mise à jour lancée par /maj (update.json), une seule fois."""
    if not res.get("notify") or res.get("notified"):
        return None
    if res.get("ok"):
        return "✅ <b>Bot à jour</b> : " + html.escape(res.get("version") or "?")
    return "⚠ <b>Mise à jour ratée</b> : " + html.escape(res.get("error") or "?") + \
        ("\nVersion en place : " + html.escape(res["version"]) if res.get("version") else "")


def poll(now: int, st: dict, token: str, chat: str, status, switch, send, get=fetch, update=None, snipe_switch=None,
         tableau=None) -> bool:
    """Lit les nouveaux messages et y répond. Renvoie True si l'état a changé (à sauvegarder tout de suite)."""
    tg = st.setdefault("tg", {})
    ups = get(token, int(tg.get("offset", 0)))
    for u in ups:
        tg["offset"] = int(u.get("update_id", 0)) + 1
        m = u.get("message") or {}
        if str((m.get("chat") or {}).get("id")) != str(chat).strip() or now - int(m.get("date", 0)) > MAX_AGE:
            continue
        reply = handle(m.get("text", ""), now, tg, status, switch, update, snipe_switch, tableau)
        if reply:
            send(reply)
    return bool(ups)
