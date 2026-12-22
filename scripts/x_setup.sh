#!/bin/sh
# Range la clé de lecture de X (Bearer Token) dans le trousseau du Mac qui passe les ordres, puis la vérifie.
# À lancer par Tim SUR LE MAC SERVEUR. La clé vient de https://console.x.com (app > Bearer Token). Rien n'est écrit sur disque.
SVC=polymarket-radar
echo "Colle le Bearer Token de ton app X (la saisie ne s'affiche pas ; macOS la demande deux fois)."
/usr/bin/security add-generic-password -U -s "$SVC" -a x_bearer_token -w || exit 1
X_BEARER_TOKEN="$(/usr/bin/security find-generic-password -s "$SVC" -a x_bearer_token -w)" /usr/bin/python3 - <<'PYEOF' || exit 1
import json, os, sys, urllib.error, urllib.request
req = urllib.request.Request("https://api.x.com/2/users/by/username/variational_io",
                             headers={"Authorization": "Bearer " + os.environ["X_BEARER_TOKEN"].strip(), "User-Agent": "radar"})
try:
    d = json.load(urllib.request.urlopen(req, timeout=15))
    print("OK : X accepte la clé, compte trouvé :", d["data"]["username"])
except urllib.error.HTTPError as e:
    sys.exit({401: "Clé refusée par X (mal copiée ?). Relance le script.", 402: "Clé valide mais pas de crédit : ajoute-en sur console.x.com.",
              403: "Accès refusé par X : vérifie l'app sur console.x.com."}.get(e.code, f"Erreur X {e.code}."))
except Exception as e:
    sys.exit(f"X injoignable : {type(e).__name__}: {e}")
PYEOF
launchctl kickstart -k "gui/$(id -u)/com.polymarket-radar.copy" 2>/dev/null || true
echo "C'est prêt. Envoie /etat au bot sur Telegram : la ligne Variational doit indiquer « X lu »."
