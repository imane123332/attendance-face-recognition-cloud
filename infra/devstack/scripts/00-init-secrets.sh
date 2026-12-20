#!/usr/bin/env bash
# Génère les secrets locaux (mot de passe du compte de service, token k3s).
# Stockés dans ~/.attendance-private/secrets.env (chmod 600), JAMAIS dans le dépôt.
# shellcheck source=common.sh
source "$(dirname "$0")/common.sh"

mkdir -p "$PRIVATE_DIR" && chmod 700 "$PRIVATE_DIR"
if [ -f "$SECRETS_FILE" ]; then
  log "Secrets déjà présents dans $SECRETS_FILE (non régénérés)"
  exit 0
fi
umask 077
cat > "$SECRETS_FILE" <<SECRETS
# Secrets du déploiement - NE PAS COMMITTER, NE PAS PARTAGER SUR GITHUB
ATTENDANCE_SVC_PASSWORD='$(openssl rand -base64 24 | tr -d '/+=' )'
K3S_TOKEN='$(openssl rand -hex 32)'
SECRETS
log "Secrets générés dans $SECRETS_FILE"
