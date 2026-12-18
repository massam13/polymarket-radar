#!/bin/sh
# Met à jour le radar de ce Mac depuis GitHub, sans passer par ~/Documents (launchd et SSH n'y ont pas accès).
# Copié dans le dossier de l'appli par install_local_watch.sh (app/update.sh). Lancé par :
#   - le portable, par SSH (commande « update » de remote.sh) ;
#   - Telegram /maj (le bot le lance détaché, avec l'argument « tg » pour envoyer le résultat après redémarrage) ;
#   - à la main : sh "$HOME/Library/Application Support/polymarket-radar/app/update.sh"
# Étapes : copie du dépôt dans le dossier d'état (src/), avance en avance rapide seulement (un historique réécrit
# est refusé), tests, puis réinstallation SEULEMENT si les tests passent. L'argent n'est pas touché : COPY_LIVE et la
# clé du trousseau restent tels quels, le réel reste allumé ou coupé comme avant.
# Résultat dans update.json (lu par le bot pour Telegram) et sur la sortie standard (lu par le portable).
trap '' HUP TERM  # la réinstallation redémarre le bot qui a pu nous lancer : ne pas mourir avec lui
STATE="$HOME/Library/Application Support/polymarket-radar"
SRC="$STATE/src"
OUT="$STATE/update.json"
LOG="$HOME/Library/Logs/polymarket-radar-update.log"
URL=https://github.com/massam13/polymarket-radar.git
VIA="${1:-}"
PY=/usr/bin/python3
[ -x "$STATE/venv/bin/python" ] && PY="$STATE/venv/bin/python"
CERTS="$("$PY" -c 'import certifi; print(certifi.where())' 2>/dev/null)"
[ -n "$CERTS" ] && export SSL_CERT_FILE="$CERTS"
mkdir -p "$STATE" "$(dirname "$LOG")"
exec 9>>"$LOG"
echo "=== $(date '+%d/%m %H:%M:%S') mise à jour ($VIA)" >&9

result() {  # result ok|ko "message"
  "$PY" - "$OUT" "$1" "$2" "$VIA" "$(git -C "$SRC" log -1 --format='%h · %s · %cd' --date=format:'%d/%m %H:%M' 2>/dev/null)" <<'PY'
import json, sys, time
out, ok, msg, via, version = sys.argv[1:6]
res = {"ok": ok == "ok", "error": None if ok == "ok" else msg, "message": msg, "version": version,
       "ts": int(time.time()), "notify": via == "tg"}
open(out, "w").write(json.dumps(res, ensure_ascii=False))
print(json.dumps(res, ensure_ascii=False))
PY
  echo "$1 : $2" >&9
  [ "$1" = ok ]
  exit $?
}

if [ ! -d "$SRC/.git" ]; then
  rm -rf "$SRC"
  /usr/bin/git clone -q "$URL" "$SRC" >&9 2>&1 || result ko "téléchargement depuis GitHub impossible (réseau ?)"
else
  /usr/bin/git -C "$SRC" fetch -q origin main >&9 2>&1 || result ko "GitHub injoignable (réseau ?)"
  /usr/bin/git -C "$SRC" merge -q --ff-only origin/main >&9 2>&1 || result ko "historique GitHub réécrit : mise à jour refusée, à faire à la main"
fi
(cd "$SRC" && "$PY" -m unittest discover -s tests -t . >&9 2>&1) || result ko "tests en échec : rien n'a été installé, l'ancienne version tourne toujours"
sh "$SRC/scripts/install_local_watch.sh" >&9 2>&1 || result ko "installation en échec (voir $LOG)"
result ok "à jour, bot redémarré"
