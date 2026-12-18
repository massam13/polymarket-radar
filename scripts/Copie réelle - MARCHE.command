#!/bin/sh
# Bouton : active la copie de paris en réel (1 $ par mise, 20 $ par jour au plus). Double-clic dans le Finder.
# Si ce Mac est relié au serveur (copy_remote_setup.sh), c'est le serveur qui est allumé.
STATE="$HOME/Library/Application Support/polymarket-radar"
HOST="$(cat "$STATE/REMOTE" 2>/dev/null)"
if [ -z "$HOST" ] && { [ ! -x "$STATE/venv/bin/python" ] || ! /usr/bin/security find-generic-password -s polymarket-radar -a poly_private_key >/dev/null 2>&1; }; then
  echo "Le réel n'est pas encore configuré : lance d'abord  sh ~/Documents/polymarket-radar/scripts/copy_live_setup.sh"
  exit 1
fi
echo "Copie en RÉEL : 1 \$ par mise, 20 \$ par jour au maximum, sur Parkan312, 0xA2770432 et 0x77266604."
[ -n "$HOST" ] && echo "Elle tournera sur le Mac serveur ($HOST)."
echo "Le VPN doit rester actif et le Mac allumé."
printf "Tape OUI pour lancer : "; read -r r
[ "$r" = "OUI" ] || { echo "Annulé, rien n'a changé."; exit 0; }
if [ -n "$HOST" ]; then
  OUT="$(/usr/bin/ssh -i "$HOME/.ssh/polymarket_radar" -o IdentitiesOnly=yes -o BatchMode=yes -o ConnectTimeout=5 "$HOST" on 2>&1)"
  case "$OUT" in *'"ok": true'*) ;; *) echo "Refusé ou serveur injoignable : $OUT"; exit 1 ;; esac
else
  rm -f "$STATE/STOP"
  touch "$STATE/COPY_LIVE"
  launchctl kickstart -k "gui/$(id -u)/com.polymarket-radar.copy" 2>/dev/null || true
fi
echo "Réel ACTIVÉ. Un message 🤖 arrivera sur Telegram à chaque ordre. Pour couper : « Copie réelle - ARRÊT.command »."
open "http://127.0.0.1:8790/reel" 2>/dev/null || true
