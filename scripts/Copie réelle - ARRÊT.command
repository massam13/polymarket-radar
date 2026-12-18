#!/bin/sh
# Bouton : coupe la copie en réel tout de suite. La simulation continue. Les paris déjà pris restent ouverts.
STATE="$HOME/Library/Application Support/polymarket-radar"
rm -f "$STATE/COPY_LIVE"
launchctl kickstart -k "gui/$(id -u)/com.polymarket-radar.copy" 2>/dev/null || true
echo "Réel COUPÉ. La simulation continue. Les paris déjà pris restent ouverts : tu peux les vendre sur polymarket.com."
