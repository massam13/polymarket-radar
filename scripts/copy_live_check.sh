#!/bin/sh
# Vérifie le compte du mode réel sans rien changer ni passer d'ordre : adresse, type de portefeuille
# et solde disponible, lus avec le SDK officiel actuel de Polymarket (polymarket-client, CLOB V2).
# À lancer par Tim, VPN allumé :
#   sh ~/Documents/polymarket-radar/scripts/copy_live_check.sh
cd "$HOME" || exit 1
STATE="$HOME/Library/Application Support/polymarket-radar"
SVC=polymarket-radar
PY="$STATE/venv/bin/python"
[ -x "$PY" ] || { echo "Pas encore configuré : lance d'abord scripts/copy_live_setup.sh"; exit 1; }
"$PY" -c 'import polymarket' 2>/dev/null || { echo "Installation du SDK Polymarket…"; "$PY" -m pip install --quiet --upgrade polymarket-client || exit 1; }
SSL_CERT_FILE="$("$PY" -c 'import certifi; print(certifi.where())' 2>/dev/null)"; export SSL_CERT_FILE
POLY_PRIVATE_KEY="$(/usr/bin/security find-generic-password -s "$SVC" -a poly_private_key -w 2>/dev/null)" \
POLY_FUNDER="$(/usr/bin/security find-generic-password -s "$SVC" -a poly_funder -w 2>/dev/null)" \
"$PY" - <<'PYEOF'
import os, re
from polymarket import SecureClient
key, funder = os.environ.get("POLY_PRIVATE_KEY", "").strip(), os.environ.get("POLY_FUNDER", "").strip()
if not re.fullmatch(r"(0x)?[0-9a-fA-F]{64}", key):
    raise SystemExit("Clé privée absente ou au mauvais format (il faut 0x + 64 caractères).")
print(f"Adresse rangée (poly_funder) : {funder}")
try:
    c = SecureClient.create(private_key=key, wallet=funder)
except Exception as e:
    raise SystemExit(f"Connexion refusée : {type(e).__name__}: {str(e)[:300]}")
print(f"Portefeuille reconnu par Polymarket : {c.wallet}  (type {c.wallet_type})")
bal = c.get_balance_allowance(asset_type="COLLATERAL")
print(f"Solde disponible (espèces) : {bal.balance / 1e6:.2f} $")
PYEOF
