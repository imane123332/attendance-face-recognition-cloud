#!/usr/bin/env bash
# (Optionnel, à lancer UNE fois sur l'hôte DevStack, en utilisateur stack)
# Active le chiffrement au repos de Swift (middlewares keymaster + encryption,
# cf. https://docs.openstack.org/swift/latest/overview_encryption.html).
# Seuls les objets écrits APRÈS l'activation sont chiffrés.
set -euo pipefail
CONF=/etc/swift/proxy-server.conf
SECRET_FILE="$HOME/.attendance-private/swift-root-secret"
[ -f "$CONF" ] || { echo "$CONF introuvable"; exit 1; }

if grep -qE '^pipeline *=.*keymaster encryption' "$CONF"; then
  echo "Chiffrement déjà actif dans le pipeline de $CONF"; exit 0
fi
mkdir -p "$(dirname "$SECRET_FILE")" && chmod 700 "$(dirname "$SECRET_FILE")"
[ -f "$SECRET_FILE" ] || (umask 077; openssl rand -base64 32 > "$SECRET_FILE")

sudo cp "$CONF" "$CONF.bak.$(date +%s)"
# 1) Pipeline : keymaster + encryption juste avant le dernier "proxy-logging proxy-server"
sudo sed -i -E '/^pipeline *=/ s/proxy-logging proxy-server *$/keymaster encryption proxy-logging proxy-server/' "$CONF"
grep -qE '^pipeline *=.*keymaster encryption proxy-logging proxy-server' "$CONF" \
  || { echo "Pipeline non reconnu : éditer $CONF à la main (voir la doc Swift)"; exit 1; }

# 2) Sections [filter:keymaster] / [filter:encryption] : le fichier d'exemple de Swift
#    les contient déjà (sans secret). On les complète, ou on les crée si absentes.
sudo SECRET="$(cat "$SECRET_FILE")" python3 - "$CONF" <<'PY'
import os, re, sys
path = sys.argv[1]
text = open(path).read()

def ensure_section(text, name, lines):
    header = f"[filter:{name}]"
    if header not in text:
        return text.rstrip("\n") + "\n\n" + header + "\n" + "\n".join(lines) + "\n"
    start = text.index(header) + len(header)
    nxt = re.search(r"^\[", text[start:], re.M)
    end = start + nxt.start() if nxt else len(text)
    body = text[start:end]
    for line in lines:
        key = line.split("=")[0].strip()
        if re.search(rf"^{re.escape(key)}\s*=", body, re.M):
            body = re.sub(rf"^{re.escape(key)}\s*=.*$", line, body, flags=re.M)
        else:
            body = "\n" + line + body
    return text[:start] + body + text[end:]

text = ensure_section(text, "keymaster", ["use = egg:swift#keymaster",
                                           "encryption_root_secret = " + os.environ["SECRET"]])
text = ensure_section(text, "encryption", ["use = egg:swift#encryption"])
open(path, "w").write(text)
PY

sudo systemctl restart devstack@s-proxy.service
echo "Chiffrement Swift activé. Secret racine : $SECRET_FILE"
echo "À sauvegarder : sans lui, les objets chiffrés deviennent illisibles."
