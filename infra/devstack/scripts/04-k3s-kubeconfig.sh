#!/usr/bin/env bash
# Récupère le kubeconfig du master k3s (installé par cloud-init) et vérifie les nœuds.
# shellcheck source=common.sh
source "$(dirname "$0")/common.sh"
require_admin_openrc

FIP=$(openstack stack output show "$STACK" master_floating_ip -f value -c output_value)
[ -n "$FIP" ] || die "IP flottante du master introuvable"
SSH="ssh -i $KEY_FILE -o StrictHostKeyChecking=accept-new -o ConnectTimeout=10 ubuntu@$FIP"

log "Attente de k3s sur le master ($FIP) - cloud-init peut prendre quelques minutes"
for i in $(seq 1 60); do
  if $SSH 'test -f /etc/rancher/k3s/k3s.yaml' 2>/dev/null; then break; fi
  sleep 10
  [ "$i" = 60 ] && die "k3s pas prêt après 10 min : $SSH 'sudo tail -50 /var/log/cloud-init-output.log'"
done

$SSH 'cat /etc/rancher/k3s/k3s.yaml' | sed "s/127.0.0.1/$FIP/" > "$PRIVATE_DIR/kubeconfig"
chmod 600 "$PRIVATE_DIR/kubeconfig"
export KUBECONFIG="$PRIVATE_DIR/kubeconfig"
log "kubeconfig : $KUBECONFIG"

if command -v kubectl >/dev/null; then
  log "Attente des 3 nœuds Ready"
  for i in $(seq 1 30); do
    READY=$(kubectl get nodes --no-headers 2>/dev/null | awk '$2=="Ready"' | wc -l)
    [ "$READY" -ge 3 ] && break
    sleep 10
  done
  kubectl get nodes -o wide
else
  echo "kubectl absent sur l'hôte : vérification depuis le master"
  $SSH 'sudo k3s kubectl get nodes -o wide'
fi
echo
echo "Pour la suite : export KUBECONFIG=$KUBECONFIG"
