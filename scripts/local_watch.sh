#!/bin/sh
# Lancé chaque minute par launchd (voir install_local_watch.sh). Lit la clé Telegram dans le trousseau, rien sur disque.
TELEGRAM_BOT_TOKEN="$(/usr/bin/security find-generic-password -s polymarket-radar -a telegram_bot_token -w 2>/dev/null)"
TELEGRAM_CHAT_ID="$(/usr/bin/security find-generic-password -s polymarket-radar -a telegram_chat_id -w 2>/dev/null)"
export TELEGRAM_BOT_TOKEN TELEGRAM_CHAT_ID
cd "$(dirname "$0")" && exec /usr/bin/python3 -m radar.local "$@"
