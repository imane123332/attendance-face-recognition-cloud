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

## C. Déploiement P1 automatisé (scripts `infra/devstack/scripts/`)

Toutes les étapes P1 de l'issue #1 sont scriptées. Elles sont idempotentes : on peut
relancer un script sans casser ce qui existe déjà. Lancer les scripts depuis la racine
du dépôt, sur l'hôte DevStack, après `source ~/devstack/openrc admin admin`.

| Script | Rôle |
|---|---|
| `00-init-secrets.sh` | génère le mot de passe de `attendance-svc` et le token k3s dans `~/.attendance-private/secrets.env` (hors dépôt, chmod 600) |
| `01-keystone-swift-terraform.sh` | **Terraform** : projet `attendance`, utilisateur `attendance-svc`, rôle `member`, rôles `teacher` / `attendance_admin`, conteneurs Swift `attendance-photos` et `student-references` (ACL, métadonnées de rétention, objet de test) |
| `02-glance-image.sh` | image Ubuntu 22.04 dans Glance |
| `03-heat-stack.sh [flavor_worker]` | keypair `attendance-key` + stack `attendance-stack` (4 VM, k3s installé automatiquement) |
| `04-k3s-kubeconfig.sh` | récupère le kubeconfig du master et attend que les 3 nœuds soient `Ready` |
| `05-private-info.sh` | écrit `deployment-info-private.md` (IP, URL Keystone, identifiants), ignoré par git |
| `06-collect-evidence.sh` | lance toutes les commandes de preuve et enregistre leur sortie dans `~/attendance-evidence/` |
| `enable-swift-encryption.sh` | (optionnel) chiffrement au repos de Swift (keymaster + encryption) |

> **Important : projet des conteneurs.** Les conteneurs Swift doivent être créés dans le
> projet `attendance` (celui du compte `attendance-svc` utilisé par l'application).
> Créés avec `openrc admin admin`, ils atterrissent dans le compte Swift du projet `admin`
> et l'application ne les voit pas. Terraform les crée avec le compte de service ; pour
> les lister à la main :
> `openstack --os-username attendance-svc --os-project-name attendance --os-password '<mdp>' container list`.

### C.1 Terraform (Keystone + stockage objet Swift)

Installer Terraform sur l'hôte DevStack (https://developer.hashicorp.com/terraform/install), puis :

```bash
infra/devstack/scripts/00-init-secrets.sh
infra/devstack/scripts/01-keystone-swift-terraform.sh
```

Ce que fait `infra/terraform/` :
- **IAM Keystone** : projet, utilisateur de service, rôle `member` et rôles applicatifs ;
- **Swift** : 2 conteneurs **privés**, avec une ACL limitée au compte de service
  (`<project_id>:<user_id>`, sans `.r:*`, donc aucune lecture anonyme) ;
- **Rétention (RGPD)** : métadonnée `X-Container-Meta-Retention-Days` (90 j pour les photos,
  365 j pour les références). La suppression effective se fait objet par objet avec
  `X-Delete-After` (l'objet de test Terraform l'utilise déjà) ;
- **Chiffrement au repos** : `enable-swift-encryption.sh` (côté cluster Swift) ;
  **en transit** : TLS sur l'Ingress.

Le mot de passe n'est jamais écrit dans un fichier Terraform : il passe par
`TF_VAR_service_user_password`. `terraform.tfstate` contient des secrets et il est ignoré par git.

## D. Glance + Heat

```bash
infra/devstack/scripts/02-glance-image.sh
infra/devstack/scripts/03-heat-stack.sh            # ou : 03-heat-stack.sh m1.medium
```

Le template `infra/heat/stack.yaml` crée `attendance-net` (10.50.0.0/24), le routeur, les
security groups, l'IP flottante et les VM `k8s-master`, `k8s-worker-1`, `k8s-worker-2`,
`postgres-db`.

**Dimensionnement :** avec les flavors par défaut (2 × m1.large + 2 × m1.medium), il faut
environ 24 Go de RAM pour les VM, en plus de DevStack. Sur une machine de 16 Go, lancer
`03-heat-stack.sh m1.medium`, ou passer `flavor_master=m1.small` dans la commande `openstack stack create`.

## E. Kubernetes (k3s) sur les VM Nova

k3s est installé **par cloud-init** : le master lance `k3s server` avec le token partagé, et
les workers le rejoignent avec `K3S_URL=https://<ip privée master>:6443`. Le security group
autorise l'UDP 8472 (flannel VXLAN), sans quoi les pods de nœuds différents ne
communiquent pas, ainsi que le TCP 6443 pour utiliser `kubectl` depuis l'hôte.

```bash
infra/devstack/scripts/04-k3s-kubeconfig.sh
export KUBECONFIG=~/.attendance-private/kubeconfig
kubectl get nodes          # 3 nœuds Ready
```

Les VM doivent pouvoir joindre Internet (téléchargement de get.k3s.io) via le routeur
DevStack. Si un nœud n'apparaît pas :
`ssh -i ~/.attendance-private/attendance-key.pem ubuntu@<ip> sudo tail -50 /var/log/cloud-init-output.log`.

### Installation manuelle (si cloud-init échoue)
Sur le master :
```bash
curl -sfL https://get.k3s.io | sh -s - server --tls-san <MASTER_FLOATING_IP>
sudo cat /var/lib/rancher/k3s/server/node-token
```
Sur chaque worker :
```bash
curl -sfL https://get.k3s.io | K3S_URL=https://<MASTER_PRIVATE_IP>:6443 K3S_TOKEN=<TOKEN> sh -
```

## E bis. Informations privées et preuves

```bash
infra/devstack/scripts/05-private-info.sh      # -> deployment-info-private.md (non commité)
infra/devstack/scripts/06-collect-evidence.sh  # -> ~/attendance-evidence/<date>/*.txt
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

Déjà fait par Terraform (section C.1). Équivalent en CLI, pour information :

```bash
source openrc admin admin
openstack project create attendance
openstack user create --project attendance --password <pwd> attendance-svc
openstack role add --project attendance --user attendance-svc member
openstack role create teacher
openstack role create attendance_admin
```

Mettre les `OS_*` du compte de service dans le Secret Kubernetes (Person 2), à partir de
`deployment-info-private.md`.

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
