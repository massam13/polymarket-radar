#!/bin/sh
# Prépare la copie de paris en réel SANS la lancer. À lancer par Tim dans un Terminal :
#   sh ~/Documents/polymarket-radar/scripts/copy_live_setup.sh
# 1. trouve un Python récent (3.11+), 2. installe polymarket-client dans un environnement à part,
# 3. range la clé du portefeuille dans le trousseau (saisie masquée, rien sur disque),
# 4. vérifie que la clé fonctionne en lisant le solde (aucun ordre passé).
# Le réel ne démarre qu'avec le bouton « Copie réelle - MARCHE.command ».
set -e
cd "$HOME"  # le dossier courant du Terminal peut avoir été supprimé (pip plante alors)
STATE="$HOME/Library/Application Support/polymarket-radar"
VENV="$STATE/venv"
SVC=polymarket-radar

echo "== 1/4 · Python récent"
PY=""
for c in /Library/Frameworks/Python.framework/Versions/3.1*/bin/python3 /opt/homebrew/bin/python3 /usr/local/bin/python3 \
         "$(command -v python3.13 || true)" "$(command -v python3.12 || true)" "$(command -v python3.11 || true)" ; do
  [ -n "$c" ] && [ -x "$c" ] && "$c" -c 'import sys; sys.exit(0 if sys.version_info >= (3, 11) else 1)' 2>/dev/null && PY="$c" && break
done
if [ -z "$PY" ]; then
  echo "Aucun Python 3.11+ trouvé (celui du Mac est trop ancien pour la bibliothèque de Polymarket)."
  echo "Installe-le depuis https://www.python.org/downloads/macos/ (bouton « Download Python »), puis relance ce script."
  exit 1
fi
echo "OK : $PY ($("$PY" --version))"

echo "== 2/4 · Bibliothèque officielle de Polymarket (polymarket-client)"
[ -x "$VENV/bin/python" ] || "$PY" -m venv "$VENV"
"$VENV/bin/python" -m pip install --quiet --upgrade pip
"$VENV/bin/python" -m pip install --quiet --upgrade polymarket-client
"$VENV/bin/python" -c 'import polymarket; print("OK : polymarket-client installé")'

echo "== 3/4 · Identifiants du portefeuille (trousseau macOS)"
echo "Conseil : un portefeuille dédié avec seulement quelques dizaines de dollars."
ask_secret() {  # $1 compte, $2 explication
  if /usr/bin/security find-generic-password -s "$SVC" -a "$1" >/dev/null 2>&1; then
    printf "%s est déjà dans le trousseau. Le remplacer ? (o/N) " "$1"; read -r r
    [ "$r" = "o" ] || [ "$r" = "O" ] || return 0
  fi
  echo "$2 (la saisie ne s'affiche pas ; macOS la demande deux fois)"
  /usr/bin/security add-generic-password -U -s "$SVC" -a "$1" -w
}
ask_secret poly_private_key "Clé privée du portefeuille. Compte e-mail Polymarket : Paramètres > Exporter la clé privée."
ask_secret poly_funder "Adresse de ton profil Polymarket (0x…, visible sous ta photo de profil sur polymarket.com)."

echo "== 4/4 · Vérification (lecture du solde, aucun ordre) — le VPN doit être actif"
POLY_PRIVATE_KEY="$(/usr/bin/security find-generic-password -s "$SVC" -a poly_private_key -w)" \
POLY_FUNDER="$(/usr/bin/security find-generic-password -s "$SVC" -a poly_funder -w)" \
"$VENV/bin/python" - <<'PYEOF'
import os, re, sys
key, funder = os.environ["POLY_PRIVATE_KEY"].strip(), os.environ["POLY_FUNDER"].strip()
if not re.fullmatch(r"(0x)?[0-9a-fA-F]{64}", key):
    n = len(key[2:] if key.startswith("0x") else key)
    sys.exit(f"La clé privée enregistrée n'a pas le bon format ({n} caractères après 0x au lieu de 64)."
             + (" C'est la longueur d'une ADRESSE : tu as sans doute collé l'adresse à la place de la clé." if n == 40 else "")
             + " Relance le script et réponds « o » pour remplacer poly_private_key.")
if not re.fullmatch(r"0x[0-9a-fA-F]{40}", funder):
    sys.exit("L'adresse enregistrée (poly_funder) doit être de la forme 0x suivie de 40 caractères. Relance le script et remplace-la.")
from polymarket import SecureClient
try:
    c = SecureClient.create(private_key=key, wallet=funder)
except Exception as e:
    sys.exit(f"Connexion refusée par Polymarket : {type(e).__name__}: {str(e)[:300]}")
bal = c.get_balance_allowance(asset_type="COLLATERAL")
usdc = bal.balance / 1e6
print(f"OK : clé acceptée par Polymarket, solde disponible {usdc:.2f} $")
if usdc < 1:
    print("Attention : moins de 1 $ disponible, les ordres seront refusés tant que le compte n'est pas approvisionné.")
PYEOF

launchctl kickstart -k "gui/$(id -u)/com.polymarket-radar.copy" 2>/dev/null || true
echo
echo "Tout est prêt. Le réel est toujours COUPÉ."
echo "Pour le lancer : double-clique sur « Copie réelle - MARCHE.command » dans ~/Documents/polymarket-radar/scripts."
