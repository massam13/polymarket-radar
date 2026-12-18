#!/bin/sh
# Côté Mac serveur : seule commande que la clé SSH du portable a le droit de lancer (voir copy_remote_setup.sh).
# Accepte status | on | off | page, rien d'autre. Copié dans le dossier de l'appli par install_local_watch.sh.
APP="$(cd "$(dirname "$0")" && pwd)"
STATE="$(dirname "$APP")"
PY=/usr/bin/python3
[ -x "$STATE/venv/bin/python" ] && PY="$STATE/venv/bin/python"
cd "$APP" || exit 1
case "$SSH_ORIGINAL_COMMAND" in
  status|on|off|page) exec "$PY" -m radar.control "$SSH_ORIGINAL_COMMAND" ;;
  *) echo '{"ok": false, "error": "commande refusée"}'; exit 1 ;;
esac
