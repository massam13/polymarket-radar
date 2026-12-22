#!/bin/sh
# Lancé par launchd (voir install_local_watch.sh). Lit les clés dans le trousseau, rien sur disque.
#   local_watch.sh        veille de sites + cote (toutes les 30 s)
#   local_watch.sh copy   copie de paris en continu (radar/copytrade.py)
STATE="$HOME/Library/Application Support/polymarket-radar"
TELEGRAM_BOT_TOKEN="$(/usr/bin/security find-generic-password -s polymarket-radar -a telegram_bot_token -w 2>/dev/null)"
TELEGRAM_CHAT_ID="$(/usr/bin/security find-generic-password -s polymarket-radar -a telegram_chat_id -w 2>/dev/null)"
export TELEGRAM_BOT_TOKEN TELEGRAM_CHAT_ID
cd "$(dirname "$0")" || exit 1
[ -d radar ] || cd ..  # lancé depuis le dépôt (scripts/) plutôt que depuis la copie installée
if [ "$1" = "copy" ]; then
  # Adresse publique de ton portefeuille (pas la clé) : pour te prévenir de tes propres ordres.
  MY_WALLET="$(/usr/bin/security find-generic-password -s polymarket-radar -a poly_funder -w 2>/dev/null)"
  export MY_WALLET
  # Lecture du compte X de Variational (scripts/x_setup.sh) ; vide si pas configurée.
  X_BEARER_TOKEN="$(/usr/bin/security find-generic-password -s polymarket-radar -a x_bearer_token -w 2>/dev/null)"
  export X_BEARER_TOKEN
  # Mode réel : la clé du portefeuille n'est lue que si Tim a activé un réel (copie COPY_LIVE ou achat Variational SNIPE_LIVE).
  if [ -f "$STATE/COPY_LIVE" ] || [ -f "$STATE/SNIPE_LIVE" ]; then
    POLY_PRIVATE_KEY="$(/usr/bin/security find-generic-password -s polymarket-radar -a poly_private_key -w 2>/dev/null)"
    POLY_FUNDER="$(/usr/bin/security find-generic-password -s polymarket-radar -a poly_funder -w 2>/dev/null)"
    COPY_KEYS_LOADED=1
    export POLY_PRIVATE_KEY POLY_FUNDER COPY_KEYS_LOADED
  fi
  # Python du mode réel (py-clob-client) s'il est installé, sinon celui du système (suffit pour la simulation).
  PY=/usr/bin/python3
  [ -x "$STATE/venv/bin/python" ] && PY="$STATE/venv/bin/python"
  # Le Python de python.org n'utilise pas les certificats du Mac : on lui donne ceux de certifi (installé avec py-clob-client).
  CERTS="$("$PY" -c 'import certifi; print(certifi.where())' 2>/dev/null)"
  [ -n "$CERTS" ] && export SSL_CERT_FILE="$CERTS"
  exec "$PY" -m radar.copytrade --loop
fi
exec /usr/bin/python3 -m radar.local "$@"
