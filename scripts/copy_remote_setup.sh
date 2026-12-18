#!/bin/sh
# À lancer sur le PORTABLE : relie ce Mac au Mac serveur pour que les deux pilotent le même bot réel.
# Après ça, ce Mac ne passe plus jamais d'ordre lui-même : son bouton et sa page Réel agissent sur le serveur.
#   sh ~/Documents/polymarket-radar/scripts/copy_remote_setup.sh          relier
#   sh ~/Documents/polymarket-radar/scripts/copy_remote_setup.sh off      délier (ce Mac redevient autonome)
# Prérequis sur le serveur : Réglages > Général > Partage > « Session à distance » activée, bot installé à jour.
cd "$HOME" || exit 1
STATE="$HOME/Library/Application Support/polymarket-radar"
KEY="$HOME/.ssh/polymarket_radar"  # chemin sans espace (utilisé sans guillemets plus bas)
mkdir -p "$STATE"

if [ "$1" = "off" ]; then
  rm -f "$STATE/REMOTE"
  echo "Liaison retirée : ce Mac pilote de nouveau son propre bot (réel coupé tant que tu ne le lances pas)."
  exit 0
fi

echo "== 1/4 · Adresse du Mac serveur"
echo "Sur le serveur : Réglages > Général > Partage > Session à distance (i). La commande affichée ressemble à"
echo "« ssh tim@Mac-de-Tim.local » : recopie ce qui suit « ssh »."
printf "Adresse : "; read -r HOST
HOST="$(printf %s "$HOST" | sed 's/^ssh //' | tr -d ' ')"
printf %s "$HOST" | grep -Eq '^[A-Za-z0-9._-]+@[A-Za-z0-9._-]+$' || { echo "Format attendu : utilisateur@nom.local"; exit 1; }

echo "== 2/4 · Clé de liaison dédiée (sur ce Mac, sans mot de passe, limitée côté serveur)"
mkdir -p "$HOME/.ssh" && chmod 700 "$HOME/.ssh"
[ -f "$KEY" ] || /usr/bin/ssh-keygen -q -t ed25519 -N "" -C polymarket-radar -f "$KEY" || exit 1
PUB="$(cat "$KEY.pub")"
echo "OK : $KEY"

SSHK="/usr/bin/ssh -i $KEY -o IdentitiesOnly=yes -o BatchMode=yes -o ConnectTimeout=10"
echo "== 3/4 · Dépôt de la clé sur le serveur"
$SSHK "$HOST" status >/dev/null 2>&1
RC=$?
if [ "$RC" != 255 ]; then
  echo "OK : clé déjà acceptée par le serveur, pas besoin de mot de passe"
else
echo "Son mot de passe de session te sera demandé une fois. Si rien ne s'affiche après 20 s : coupe le VPN et relance."
echo "La clé n'y aura droit qu'à 4 commandes : état, marche, arrêt, page du tableau. Rien d'autre."
/usr/bin/ssh -o PubkeyAuthentication=no -o ConnectTimeout=10 "$HOST" "sh -s '$PUB'" <<'REMOTE' || { echo "Échec : vérifie l'adresse et que la Session à distance est activée sur le serveur."; exit 1; }
umask 077
mkdir -p "$HOME/.ssh" && touch "$HOME/.ssh/authorized_keys"
grep -v ' polymarket-radar$' "$HOME/.ssh/authorized_keys" > "$HOME/.ssh/authorized_keys.tmp" || true
printf 'restrict,command="sh \\"%s/Library/Application Support/polymarket-radar/app/remote.sh\\"" %s\n' "$HOME" "$1" >> "$HOME/.ssh/authorized_keys.tmp"
mv "$HOME/.ssh/authorized_keys.tmp" "$HOME/.ssh/authorized_keys"
[ -f "$HOME/Library/Application Support/polymarket-radar/app/remote.sh" ] || echo "ATTENTION : bot pas à jour sur le serveur. Là-bas : git pull puis sh scripts/install_local_watch.sh"
echo "OK : clé déposée sur le serveur"
REMOTE
fi

echo "== 4/4 · Essai"
OUT="$($SSHK "$HOST" status 2>&1)"
case "$OUT" in
  *'"ok": true'*) ;;
  *) echo "Le serveur ne répond pas comme prévu : $OUT"; echo "Rien n'est relié."; exit 1 ;;
esac
printf %s "$HOST" > "$STATE/REMOTE"
rm -f "$STATE/COPY_LIVE"
launchctl kickstart -k "gui/$(id -u)/com.polymarket-radar.copy" 2>/dev/null || true
case "$OUT" in *'"live": true'*) S="ACTIVÉ" ;; *) S="coupé" ;; esac
echo
echo "Relié. Réel sur le serveur : $S."
echo "Ce Mac ne passe plus d'ordre. Son bouton (http://127.0.0.1:8790/reel) et ses fichiers MARCHE / ARRÊT agissent sur le serveur."
