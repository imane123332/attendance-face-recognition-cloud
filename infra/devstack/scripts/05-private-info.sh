#!/usr/bin/env bash
# Génère deployment-info-private.md à la racine du dépôt (déjà dans .gitignore).
# À transmettre à Person 2 par un canal privé, jamais sur GitHub.
# shellcheck source=common.sh
source "$(dirname "$0")/common.sh"
require_admin_openrc
load_secrets

OUT="$REPO_ROOT/deployment-info-private.md"
out() { openstack stack output show "$STACK" "$1" -f value -c output_value 2>/dev/null || echo "?"; }
HOST_IP=$(echo "$OS_AUTH_URL" | sed -E 's#^https?://([^/:]+).*#\1#')

umask 077
cat > "$OUT" <<INFO
# Informations de déploiement - PRIVÉ (ne pas committer)

Généré le $(date '+%Y-%m-%d %H:%M')

| Élément | Valeur |
|---|---|
| Hôte DevStack | $HOST_IP |
| URL Keystone (OS_AUTH_URL) | $OS_AUTH_URL |
| Région | ${OS_REGION_NAME:-RegionOne} |
| Projet | $PROJECT |
| Utilisateur de service | $SVC_USER |
| Mot de passe de service | $ATTENDANCE_SVC_PASSWORD |
| Conteneurs Swift | attendance-photos, student-references |
| IP flottante master | $(out master_floating_ip) |
| IP privée master | $(out master_private_ip) |
| IP privée worker 1 | $(out worker1_private_ip) |
| IP privée worker 2 | $(out worker2_private_ip) |
| IP privée DB | $(out db_private_ip) |
| Clé SSH | $KEY_FILE (utilisateur ubuntu) |
| kubeconfig | $PRIVATE_DIR/kubeconfig |

## Valeurs pour infra/k8s (Person 2)
- ConfigMap : \`OS_AUTH_URL=$OS_AUTH_URL\`, \`OS_PROJECT_NAME=$PROJECT\`, \`STORAGE_BACKEND=swift\`
- Secret : \`OS_USERNAME=$SVC_USER\`, \`OS_PASSWORD=<mot de passe ci-dessus>\`
INFO
cd "$REPO_ROOT" || die "dépôt introuvable : $REPO_ROOT"
if git check-ignore -q deployment-info-private.md; then
  log "Écrit : $OUT (ignoré par git ✔)"
else
  die "$OUT n'est PAS ignoré par git : vérifier .gitignore avant tout commit"
fi
