#!/usr/bin/env bash
# Exécute toutes les commandes "Preuves à capturer" de l'issue #1 et enregistre
# leur sortie dans ~/attendance-evidence/<date>/ (hors dépôt : contient des IP).
# Faire aussi une capture d'écran du terminal pour chaque commande.
# shellcheck source=common.sh
source "$(dirname "$0")/common.sh"
require_admin_openrc

DIR="$HOME/attendance-evidence/$(date +%Y%m%d-%H%M%S)"
mkdir -p "$DIR"
run() {  # run <nom_fichier> <commande...>
  local f="$DIR/$1.txt"; shift
  { echo "\$ $*"; echo; "$@" 2>&1 || echo "(code retour $?)"; } | tee "$f"
  echo
}

run 01-service-list           openstack service list
run 02-endpoint-list          openstack endpoint list
run 03-project-user           sh -c "openstack project show $PROJECT && openstack role assignment list --project $PROJECT --names"
# Les conteneurs sont dans le projet attendance : on les liste avec le compte de service
run 04-container-list         as_svc openstack container list
run 05-container-acl-photos   as_svc openstack container show attendance-photos
run 06-object-list-photos     as_svc openstack object list attendance-photos
run 07-object-list-references as_svc openstack object list student-references
run 08-image-list             openstack image list
run 09-stack-show             openstack stack show "$STACK"
run 10-stack-outputs          openstack stack output show "$STACK" --all
run 11-server-list            openstack server list
if [ -f "$PRIVATE_DIR/kubeconfig" ] && command -v kubectl >/dev/null; then
  run 12-kubectl-get-nodes    env KUBECONFIG="$PRIVATE_DIR/kubeconfig" kubectl get nodes -o wide
fi
log "Preuves enregistrées dans $DIR"
