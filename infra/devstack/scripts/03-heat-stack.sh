#!/usr/bin/env bash
# Keypair + stack Heat (réseau, security groups, 4 VM, k3s installé par cloud-init).
# Usage : 03-heat-stack.sh [flavor_worker]   (ex. m1.medium sur une petite machine)
# shellcheck source=common.sh
source "$(dirname "$0")/common.sh"
require_admin_openrc
load_secrets
FLAVOR_WORKER="${1:-m1.large}"

if ! openstack keypair show "$KEYPAIR" >/dev/null 2>&1; then
  log "Création de la keypair $KEYPAIR -> $KEY_FILE"
  umask 077
  openstack keypair create "$KEYPAIR" > "$KEY_FILE"
  chmod 600 "$KEY_FILE"
else
  log "Keypair $KEYPAIR déjà présente"
  [ -f "$KEY_FILE" ] || echo "ATTENTION : clé privée absente de $KEY_FILE (créée ailleurs ?)"
fi

if openstack stack show "$STACK" >/dev/null 2>&1; then
  log "Stack $STACK déjà existant"
else
  log "Création du stack $STACK (flavor_worker=$FLAVOR_WORKER)"
  openstack stack create --wait --timeout 60 \
    -t "$REPO_ROOT/infra/heat/stack.yaml" \
    --parameter key_name="$KEYPAIR" \
    --parameter image="$IMAGE" \
    --parameter flavor_worker="$FLAVOR_WORKER" \
    --parameter k3s_token="$K3S_TOKEN" \
    "$STACK"
fi
openstack stack show "$STACK" -c stack_name -c stack_status -c stack_status_reason
openstack stack output show "$STACK" --all
openstack server list
