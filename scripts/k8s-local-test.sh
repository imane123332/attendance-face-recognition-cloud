#!/usr/bin/env bash
# Test local complet : cluster kind + ingress-nginx + 6 images locales + PostgreSQL initialisé.
# Prérequis : docker, kind, kubectl. Lancer depuis n'importe où : le script se place à la racine du projet.
set -euo pipefail
cd "$(dirname "$0")/.."
CLUSTER=attendance
NS=attendance

echo "==> 1. Cluster kind (ports 80/443 exposés sur l'hôte)"
cat > /tmp/kind-attendance.yaml <<'EOF'
kind: Cluster
apiVersion: kind.x-k8s.io/v1alpha4
nodes:
- role: control-plane
  kubeadmConfigPatches:
  - |
    kind: InitConfiguration
    nodeRegistration:
      kubeletExtraArgs:
        node-labels: "ingress-ready=true"
  extraPortMappings:
  - {containerPort: 80, hostPort: 80, protocol: TCP}
  - {containerPort: 443, hostPort: 443, protocol: TCP}
EOF
kind get clusters | grep -qx "$CLUSTER" || kind create cluster --name "$CLUSTER" --config /tmp/kind-attendance.yaml

echo "==> 2. Ingress-nginx"
kubectl apply -f https://raw.githubusercontent.com/kubernetes/ingress-nginx/main/deploy/static/provider/kind/deploy.yaml
kubectl wait --namespace ingress-nginx --for=condition=ready pod \
  --selector=app.kubernetes.io/component=controller --timeout=240s

echo "==> 3. Build des images locales et chargement dans kind"
for pair in auth-service:attendance-auth student-service:attendance-student \
            face-recognition-service:attendance-face attendance-service:attendance-attendance \
            notification-service:attendance-notification frontend:attendance-frontend; do
  dir=${pair%%:*}; img=${pair##*:}
  docker build -t "$img:local" "services/$dir"
  kind load docker-image "$img:local" --name "$CLUSTER"
done

echo "==> 4. Namespace, secret de développement, application"
kubectl apply -f infra/k8s/namespace.yaml
kubectl apply -f infra/k8s/secret.example.yaml   # secret de DEV uniquement (valeurs change-me)
kubectl apply -k infra/local

echo "==> 5. Attente des pods"
kubectl -n $NS rollout status statefulset/postgres --timeout=300s
kubectl -n $NS rollout status deploy/kafka --timeout=300s
kubectl -n $NS rollout status deploy/zookeeper --timeout=300s
for d in auth-service student-service attendance-service notification-service frontend face-recognition-service; do
  kubectl -n $NS rollout status deploy/$d --timeout=600s
done

echo "==> 6. Vérification du schéma PostgreSQL (initdb)"
kubectl -n $NS exec statefulset/postgres -- psql -U attendance -d attendance -tAc "\dt" | head -20

echo "==> 7. Tests de routage via l'Ingress (Host: attendance.local)"
check() {
  code=$(curl -s -o /dev/null -w "%{http_code}" -H "Host: attendance.local" "http://localhost$1")
  echo "  $code  $1   (attendu : $2)"
}
check "/"                          "200  (frontend)"
check "/api/auth/me"          "401/403 (routage auth OK)"
check "/api/students"              "401/403 (routage students OK)"
check "/api/sessions"              "401/403 (routage attendance OK)"
echo "Un 404 signifie que la réécriture de l'Ingress est fausse."
echo
echo "Ouvrir l'app : http://localhost  (Host attendance.local : ajouter '127.0.0.1 attendance.local' dans /etc/hosts)"
