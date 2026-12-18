#!/bin/sh
# Bouton : coupe la copie en réel tout de suite. La simulation continue. Les paris déjà pris restent ouverts.
# Si ce Mac est relié au serveur (copy_remote_setup.sh), c'est le serveur qui est coupé.
STATE="$HOME/Library/Application Support/polymarket-radar"
HOST="$(cat "$STATE/REMOTE" 2>/dev/null)"
rm -f "$STATE/COPY_LIVE"
if [ -n "$HOST" ]; then
  OUT="$(/usr/bin/ssh -i "$HOME/.ssh/polymarket_radar" -o IdentitiesOnly=yes -o BatchMode=yes -o ConnectTimeout=5 "$HOST" off 2>&1)"
  case "$OUT" in *'"ok": true'*) ;; *) echo "⚠ Serveur injoignable, le réel y tourne peut-être encore : $OUT"; exit 1 ;; esac
else
  launchctl kickstart -k "gui/$(id -u)/com.polymarket-radar.copy" 2>/dev/null || true
fi
echo "Réel COUPÉ. La simulation continue. Les paris déjà pris restent ouverts : tu peux les vendre sur polymarket.com."
