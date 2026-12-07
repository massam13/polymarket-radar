#!/bin/sh
# Installe (ou met à jour) la veille à la minute sur ce Mac.
#   sh scripts/install_local_watch.sh            installer / mettre à jour après un git pull
#   sh scripts/install_local_watch.sh uninstall  tout retirer
# Le code est copié dans ~/Library/Application Support : launchd n'a pas le droit de lire ~/Documents.
set -e
LABEL=com.polymarket-radar.local
APP="$HOME/Library/Application Support/polymarket-radar/app"
PLIST="$HOME/Library/LaunchAgents/$LABEL.plist"
LOG="$HOME/Library/Logs/polymarket-radar-local.log"
REPO="$(cd "$(dirname "$0")/.." && pwd)"

launchctl bootout "gui/$(id -u)/$LABEL" 2>/dev/null || true
if [ "$1" = "uninstall" ]; then
  rm -rf "$APP" "$PLIST"
  echo "Veille locale retirée (état conservé dans ~/Library/Application Support/polymarket-radar)."
  exit 0
fi

rm -rf "$APP" && mkdir -p "$APP" "$HOME/Library/LaunchAgents"
cp -R "$REPO/radar" "$APP/radar"
find "$APP" -name __pycache__ -prune -exec rm -rf {} +
cp "$REPO/scripts/local_watch.sh" "$APP/local_watch.sh"

cat > "$PLIST" <<PL
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>Label</key><string>$LABEL</string>
  <key>ProgramArguments</key><array><string>/bin/sh</string><string>$APP/local_watch.sh</string></array>
  <key>StartInterval</key><integer>60</integer>
  <key>RunAtLoad</key><true/>
  <key>StandardOutPath</key><string>$LOG</string>
  <key>StandardErrorPath</key><string>$LOG</string>
  <key>ProcessType</key><string>Background</string>
</dict>
</plist>
PL
launchctl bootstrap "gui/$(id -u)" "$PLIST"
echo "Veille locale installée : toutes les 60 s. Journal : $LOG"
