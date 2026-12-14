# Déploiement sur OpenStack DevStack

## A. Prérequis
- Machine Linux (Ubuntu 22.04 recommandé) avec virtualisation, 16+ GB RAM (lab).
- Accès sudo.
- Git, Docker (pour build images), kubectl.

## B. Installer DevStack

```bash
sudo useradd -s /bin/bash -d /opt/stack -m stack || true
echo "stack ALL=(ALL) NOPASSWD: ALL" | sudo tee /etc/sudoers.d/stack
sudo -u stack -i
git clone https://opendev.org/openstack/devstack
cd devstack
```

Copier le fichier `infra/devstack/local.conf` de ce projet dans `devstack/local.conf`, puis :

```bash
./stack.sh
```

Vérifier :
```bash
source openrc admin admin
openstack service list   # doit inclure keystone, nova, neutron, glance, swift, heat
openstack endpoint list
```

## C. Swift (stockage objet)

DevStack avec la config fournie active Swift. Tester :

```bash
source openrc admin admin
openstack container create attendance-photos
openstack container create student-references
openstack container list
# test upload
echo "hello" > /tmp/test.txt
openstack object create attendance-photos /tmp/test.txt
openstack object list attendance-photos
```

Bonnes pratiques (projet) :
- conteneurs privés (pas de lecture publique) ;
- utiliser des credentials de service Keystone (pas admin en prod) ;
- activer la politique de rétention / lifecycle selon RGPD.

## D. Provisionner l'infra avec Heat

```bash
source openrc admin admin
# image Ubuntu cloud
wget -O /tmp/ubuntu-22.04.img https://cloud-images.ubuntu.com/jammy/current/jammy-server-cloudimg-amd64.img
openstack image create ubuntu-22.04 --disk-format qcow2 --container-format bare --file /tmp/ubuntu-22.04.img --public

# keypair
openstack keypair create attendance-key > ~/.ssh/attendance-key.pem
chmod 600 ~/.ssh/attendance-key.pem

# stack
openstack stack create -t infra/heat/stack.yaml \
  --parameter key_name=attendance-key \
  --parameter image=ubuntu-22.04 \
  attendance-stack

openstack stack show attendance-stack
openstack stack output show --all attendance-stack
```

## E. Installer Kubernetes sur les VM Nova

Option simple (lab) : **k3s**.

Sur le master (SSH via floating IP) :
```bash
curl -sfL https://get.k3s.io | sh -
sudo cat /var/lib/rancher/k3s/server/node-token
```

Sur chaque worker :
```bash
curl -sfL https://get.k3s.io | K3S_URL=https://<MASTER_PRIVATE_IP>:6443 K3S_TOKEN=<TOKEN> sh -
```

Récupérer kubeconfig :
```bash
scp ubuntu@<MASTER_FLOATING_IP>:/etc/rancher/k3s/k3s.yaml ./kubeconfig
# remplacer 127.0.0.1 par l'IP flottante du master
export KUBECONFIG=./kubeconfig
kubectl get nodes
```

## F. Build & push des images

```bash
# exemple avec un registre local ou GHCR
REGISTRY=ghcr.io/<org>
docker build -t $REGISTRY/attendance-auth:latest services/auth-service
docker build -t $REGISTRY/attendance-student:latest services/student-service
docker build -t $REGISTRY/attendance-face:latest services/face-recognition-service
docker build -t $REGISTRY/attendance-attendance:latest services/attendance-service
docker build -t $REGISTRY/attendance-notification:latest services/notification-service
docker build -t $REGISTRY/attendance-frontend:latest services/frontend

docker push $REGISTRY/attendance-auth:latest
# ... (idem)
```

Pour un lab sans registre public : `docker save`/`docker load` sur les nœuds, ou registre local.

## G. Déployer sur Kubernetes

1. Éditer `infra/k8s/configmap.yaml` (endpoints Keystone/Swift internes).
2. Créer les secrets réels depuis `infra/k8s/secret.example.yaml` (ne pas commiter les vrais secrets).
3. Appliquer :

```bash
kubectl apply -k infra/k8s/
kubectl -n attendance get pods
kubectl -n attendance get svc
```

4. Initialiser la DB (une fois) :
```bash
kubectl -n attendance cp sql/001_schema.sql postgres-0:/tmp/001_schema.sql
kubectl -n attendance exec -it postgres-0 -- psql -U attendance -d attendance -f /tmp/001_schema.sql
kubectl -n attendance cp sql/002_seed.sql postgres-0:/tmp/002_seed.sql
kubectl -n attendance exec -it postgres-0 -- psql -U attendance -d attendance -f /tmp/002_seed.sql
```

## H. Configurer Keystone (IAM)

```bash
source openrc admin admin
openstack project create attendance
openstack user create --project attendance --password <pwd> attendance-svc
openstack role add --project attendance --user attendance-svc member

# rôles applicatifs (option)
openstack role create teacher
openstack role create attendance_admin
```

Configurer `OS_*` dans le Secret Kubernetes pour le compte de service.

## I. Vérification end-to-end

1. Ouvrir le frontend (NodePort ou Ingress).
2. Se connecter (teacher@demo.local / teacher123 en mode démo local).
3. Créer module, ajouter étudiants, uploader photos de référence.
4. Importer la liste officielle (CSV).
5. Uploader la photo de séance.
6. Vérifier les topics Kafka / logs des consumers.
7. Consulter la liste P/A et exporter le CSV.

## J. Observabilité (option recommandée)

```bash
# Exemple: kube-prometheus-stack (Helm)
helm repo add prometheus-community https://prometheus-community.github.io/helm-charts
helm install monitoring prometheus-community/kube-prometheus-stack -n monitoring --create-namespace
```

Ajouter Loki/Promtail pour logs, et OpenTelemetry Collector pour traces.
