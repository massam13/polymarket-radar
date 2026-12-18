#!/bin/sh
# Bouton : active la copie de paris en réel (1 $ par mise, 20 $ par jour au plus). Double-clic dans le Finder.
STATE="$HOME/Library/Application Support/polymarket-radar"
if [ ! -x "$STATE/venv/bin/python" ] || ! /usr/bin/security find-generic-password -s polymarket-radar -a poly_private_key >/dev/null 2>&1; then
  echo "Le réel n'est pas encore configuré : lance d'abord  sh ~/Documents/polymarket-radar/scripts/copy_live_setup.sh"
  exit 1
fi
echo "Copie en RÉEL : 1 \$ par mise, 20 \$ par jour au maximum, sur Parkan312, 0xA2770432 et 0x77266604."
echo "Le VPN doit rester actif et le Mac allumé."
printf "Tape OUI pour lancer : "; read -r r
[ "$r" = "OUI" ] || { echo "Annulé, rien n'a changé."; exit 0; }
rm -f "$STATE/STOP"
touch "$STATE/COPY_LIVE"
launchctl kickstart -k "gui/$(id -u)/com.polymarket-radar.copy" 2>/dev/null || true
echo "Réel ACTIVÉ. Un message 🤖 arrivera sur Telegram à chaque ordre. Pour couper : « Copie réelle - ARRÊT.command »."
open "http://127.0.0.1:8790/reel" 2>/dev/null || true
