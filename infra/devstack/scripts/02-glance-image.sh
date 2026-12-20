#!/usr/bin/env bash
# Image Ubuntu 22.04 cloud dans Glance (utilisée par le stack Heat).
# shellcheck source=common.sh
source "$(dirname "$0")/common.sh"
require_admin_openrc

if openstack image show "$IMAGE" >/dev/null 2>&1; then
  log "Image $IMAGE déjà présente"
else
  IMG=/tmp/jammy-server-cloudimg-amd64.img
  [ -f "$IMG" ] || { log "Téléchargement de l'image Ubuntu 22.04"; wget -O "$IMG" https://cloud-images.ubuntu.com/jammy/current/jammy-server-cloudimg-amd64.img; }
  log "Upload dans Glance"
  openstack image create "$IMAGE" --disk-format qcow2 --container-format bare --file "$IMG" --public
fi
openstack image list
