#!/bin/sh
# Côté Mac serveur : seule commande que la clé SSH du portable a le droit de lancer (voir copy_remote_setup.sh).
# Accepte status | on | off | page | simpage | update | follow 0x… | unfollow 0x… (adresse vérifiée), rien d'autre. Copié dans le dossier de l'appli par install_local_watch.sh.
APP="$(cd "$(dirname "$0")" && pwd)"
STATE="$(dirname "$APP")"
PY=/usr/bin/python3
[ -x "$STATE/venv/bin/python" ] && PY="$STATE/venv/bin/python"
cd "$APP" || exit 1
case "$SSH_ORIGINAL_COMMAND" in
  status|on|off|page|simpage) exec "$PY" -m radar.control "$SSH_ORIGINAL_COMMAND" ;;
  update) exec /bin/sh "$APP/update.sh" ssh ;;  # dépôt GitHub de Tim, tests, puis réinstallation (voir self_update.sh)
  "follow 0x"*|"unfollow 0x"*)
    set -f; set -- $SSH_ORIGINAL_COMMAND
    [ $# -eq 2 ] && printf %s "$2" | grep -Eq '^0x[0-9a-fA-F]{40}$' || { echo '{"ok": false, "error": "commande refusée"}'; exit 1; }
    exec "$PY" -m radar.control "$1" "$2" ;;
  *) echo '{"ok": false, "error": "commande refusée"}'; exit 1 ;;
esac
