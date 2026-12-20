# Messages à envoyer à l’équipe (FR)

Ci-dessous, 3 messages prêts à copier-coller. Remplace « Personne 1 / 2 / 3 » par les prénoms si tu veux.

---

## Message commun à envoyer aux 3

Salut,

On a réparti le travail restant pour le déploiement OpenStack en **3 rôles indépendants**. Chacun peut travailler de son côté sans attendre les autres.

Règles communes :
1. Lis le fichier `TEAM_DEPLOYMENT_PLAN_3_PEOPLE.md` dans le repo.
2. Travaille sur ta propre branche, pas directement sur `main` :
   - Personne 1 : `deploy/openstack-infra`
   - Personne 2 : `deploy/container-k8s`
   - Personne 3 : `deploy/demo-evidence`
3. Ne commit **jamais** :
   - `.env`
   - `infra/k8s/secret.yaml` avec de vrais secrets
   - `deployment-info-private.md`
   - clé SSH privée
   - photos réelles d’étudiants sans autorisation
4. **Ne fusionne pas sur `main` maintenant.** Garde tes modifications sur ta branche jusqu’à ce que tout fonctionne.
5. On fera une intégration finale ensemble à la fin, et seulement après validation on fusionnera les branches dans `main`.

L’objectif final : démontrer le flux complet  
**photo → Swift → Kafka → reconnaissance faciale → PostgreSQL → liste P/A → export CSV**.

---

## Message pour la Personne 1 — Infrastructure OpenStack

Salut,

Tu es responsable de la partie **infrastructure cloud / OpenStack**.

Ta branche :

```powershell
git checkout -b deploy/openstack-infra
```

Ce que tu dois faire :

### 1. Installer DevStack
- Installe DevStack sur une machine Ubuntu.
- Utilise le fichier du projet : `infra/devstack/local.conf`.
- Ce fichier active déjà Swift et Heat.

### 2. Vérifier les services OpenStack
Après installation :

```bash
source openrc admin admin
openstack service list
openstack endpoint list
```

Vérifie que ces services sont présents :
- Keystone
- Nova
- Neutron
- Glance
- Swift
- Heat

### 3. Configurer Keystone (IAM)
Crée :
- le projet `attendance`
- l’utilisateur de service `attendance-svc`
- le rôle `member`

Commandes indicatives :

```bash
openstack project create attendance
openstack user create --project attendance --password <MOT_DE_PASSE> attendance-svc
openstack role add --project attendance --user attendance-svc member
```

Tu peux aussi créer les rôles `teacher` et `attendance_admin` si tu veux.

### 4. Créer les conteneurs Swift
```bash
openstack container create attendance-photos
openstack container create student-references
openstack container list
```

Fais un test rapide :

```bash
echo "test" > /tmp/test.txt
openstack object create attendance-photos /tmp/test.txt
openstack object list attendance-photos
```

### 5. Préparer l’image Glance
```bash
wget -O /tmp/ubuntu-22.04.img https://cloud-images.ubuntu.com/jammy/current/jammy-server-cloudimg-amd64.img
openstack image create ubuntu-22.04 \
  --disk-format qcow2 \
  --container-format bare \
  --file /tmp/ubuntu-22.04.img \
  --public
```

### 6. Déployer l’infrastructure avec Heat
Utilise `infra/heat/stack.yaml` :

```bash
openstack keypair create attendance-key > attendance-key.pem
chmod 600 attendance-key.pem

openstack stack create -t infra/heat/stack.yaml \
  --parameter key_name=attendance-key \
  --parameter image=ubuntu-22.04 \
  attendance-stack
```

Vérifie :

```bash
openstack stack show attendance-stack
openstack stack output show attendance-stack --all
openstack server list
```

Les VMs attendues sont :
- `k8s-master`
- `k8s-worker-1`
- `k8s-worker-2`
- `postgres-db`

### 7. Installer Kubernetes (k3s) sur les VMs
Sur le master :

```bash
curl -sfL https://get.k3s.io | sh -
sudo cat /var/lib/rancher/k3s/server/node-token
```

Sur chaque worker :

```bash
curl -sfL https://get.k3s.io | K3S_URL=https://<IP_PRIVEE_MASTER>:6443 K3S_TOKEN=<TOKEN> sh -
```

Vérifie :

```bash
kubectl get nodes
```

Tous les nœuds doivent être `Ready`.

### 8. Préparer les informations privées
Crée un fichier local **non commité** :

```text
deployment-info-private.md
```

Mets-y :
- IP du host DevStack
- URL Keystone : `http://<IP>:5000/v3`
- IP flottante du master
- IPs privées des workers
- IP privée de la DB
- identifiants `attendance-svc`
- emplacement de la clé SSH

### 9. Capturer les preuves
Fais des captures pour :
- `openstack service list`
- `openstack container list`
- `openstack object list attendance-photos`
- `openstack object list student-references`
- `openstack stack show attendance-stack`
- `openstack server list`
- `kubectl get nodes`

### Important
Tu ne modifies pas :
- `services/`
- `infra/k8s/`
- les données de démo

Quand tu as fini : reste sur ta branche (ne merge pas sur `main`) et envoie-moi les informations privées **en privé**, pas sur GitHub.

---

## Message pour la Personne 2 — Docker + Kubernetes

Salut,

Tu es responsable de la partie **conteneurs Docker et manifests Kubernetes**.

Ta branche :

```powershell
git checkout -b deploy/container-k8s
```

Tu n’as pas besoin d’installer DevStack. Tu prépares tout pour que le déploiement soit prêt.

### 1. Construire les 6 images Docker
Depuis la racine du repo :

```powershell
docker build -t ghcr.io/imane123332/attendance-auth:latest services/auth-service
docker build -t ghcr.io/imane123332/attendance-student:latest services/student-service
docker build -t ghcr.io/imane123332/attendance-face:latest services/face-recognition-service
docker build -t ghcr.io/imane123332/attendance-attendance:latest services/attendance-service
docker build -t ghcr.io/imane123332/attendance-notification:latest services/notification-service
docker build -t ghcr.io/imane123332/attendance-frontend:latest services/frontend
```

### 2. Pousser les images vers GHCR
```powershell
docker login ghcr.io -u imane123332

docker push ghcr.io/imane123332/attendance-auth:latest
docker push ghcr.io/imane123332/attendance-student:latest
docker push ghcr.io/imane123332/attendance-face:latest
docker push ghcr.io/imane123332/attendance-attendance:latest
docker push ghcr.io/imane123332/attendance-notification:latest
docker push ghcr.io/imane123332/attendance-frontend:latest
```

### 3. Mettre à jour les manifests Kubernetes
Travaille uniquement dans `infra/k8s/`.

Vérifie :
- les noms d’images correspondent à ceux de GHCR
- le namespace est `attendance`
- le ConfigMap contient :
  - `STORAGE_BACKEND=swift`
  - `SWIFT_CONTAINER_PHOTOS=attendance-photos`
  - `SWIFT_CONTAINER_REFERENCES=student-references`
  - `KAFKA_BOOTSTRAP_SERVERS=kafka:9092`
  - `OS_AUTH_URL=http://KEYSTONE_HOST_IP:5000/v3`

Laisse **KEYSTONE_HOST_IP** comme placeholder pour l’instant. On le remplacera lors de l’intégration finale avec l’IP donnée par la Personne 1.

Vérifie aussi :
- `secret.example.yaml` reste un modèle
- ne crée pas de vrai `secret.yaml` avec des secrets dans Git
- le HPA existe pour `face-recognition-service` et `attendance-service`
- l’Ingress autorise les uploads avec `proxy-body-size: 20m`

### 4. Valider les manifests sans cluster
Si le cluster n’est pas encore prêt :

```bash
kubectl apply -k infra/k8s/ --dry-run=client
```

### 5. Écrire les notes de déploiement
Crée :

```text
docs/k8s-deployment-notes.md
```

Mets-y :
- la liste des images poussées
- les commandes `kubectl apply`
- la liste des placeholders à remplacer à l’intégration
- les éventuelles modifications faites dans les manifests

### Important
Tu ne touches pas :
- DevStack
- Keystone
- Swift
- Heat
- les données de démo

Quand tu as fini : reste sur ta branche (ne merge pas sur `main`) et dis-moi quels placeholders restent à remplir.

---

## Message pour la Personne 3 — Démo, preuves et rapport

Salut,

Tu es responsable de la partie **données de démo, tests, preuves et rapport final**.

Ta branche :

```powershell
git checkout -b deploy/demo-evidence
```

Tu n’as pas besoin de configurer OpenStack ni Kubernetes. Tu prépares tout pour que la démo et le rapport soient prêts.

### 1. Préparer les données de démo
Crée localement :

```text
demo-data/
  official_list.csv
  photos/
```

Dans `official_list.csv` :

```csv
student_number
S001
S002
S003
S004
S005
```

Prépare :
- 3 à 5 photos de référence
- 1 photo de groupe avec certains étudiants présents
- le CSV de la liste officielle

Important : ne mets pas de vraies photos d’étudiants sur GitHub sans autorisation. Garde-les localement ou utilise des photos de démo/synthétiques.

### 2. Créer la checklist de test
Crée :

```text
docs/e2e-test-checklist.md
```

Avec les étapes :
- connexion
- création d’un module
- création des étudiants
- inscription des étudiants au module
- upload des photos de référence
- import de la liste officielle CSV
- upload de la photo de groupe
- attente que la session passe en `COMPLETED`
- affichage des présences P/A
- export CSV
- vérification des objets Swift
- vérification des lignes PostgreSQL

### 3. Créer la checklist des preuves
Crée :

```text
docs/evidence-checklist.md
```

Liste les captures à prendre :
- services OpenStack
- conteneurs et objets Swift
- stack Heat
- nœuds k3s
- pods/services/HPA Kubernetes
- interface web
- tableau P/A
- CSV exporté
- table `attendance_records` dans PostgreSQL

### 4. Préparer le squelette du rapport
Crée :

```text
docs/final-report-template.md
```

Avec :
- titre
- noms des membres de l’équipe
- cours
- objectif du projet
- schéma d’architecture
- justification des concepts cloud
- étapes de déploiement
- étapes de démonstration
- emplacement des screenshots
- conclusion

Tu peux réutiliser :
- `docs/architecture.md`
- `docs/justification-cloud.md`
- `docs/guide-utilisation.md`
- `docs/deploiement-devstack.md`

### 5. Tester en local si Docker fonctionne
Si Docker est disponible :
- lance `docker compose up --build -d`
- teste le flux complet
- note les bugs dans :

```text
docs/bugs-found.md
```

### Important
Tu ne touches pas :
- `infra/`
- `services/`
- Dockerfiles
- la configuration OpenStack

Quand tu as fini : reste sur ta branche (ne merge pas sur `main`) et préviens-moi que la démo est prête.

---

## Message pour l’intégration finale (à envoyer quand les 3 ont fini)

Salut,

On passe à l’intégration finale maintenant.

1. Personne 1 : envoie-moi en privé l’URL Keystone, les IPs et les identifiants de service. Ne les mets pas sur GitHub.
2. Personne 2 : remplace `KEYSTONE_HOST_IP` et les placeholders dans les manifests, puis lance :
   ```bash
   kubectl apply -k infra/k8s/
   kubectl -n attendance get pods,svc,hpa
   ```
3. Personne 3 : lance la démo complète et capture toutes les preuves.
4. On vérifie ensemble :
   ```text
   photo → Swift → Kafka → reconnaissance faciale → PostgreSQL → P/A → CSV
   ```

Contrôles finaux :
```bash
openstack object list attendance-photos
openstack object list student-references
kubectl -n attendance get pods,svc,hpa
```

Et dans PostgreSQL :
```sql
SELECT * FROM attendance_sessions;
SELECT student_id, status, confidence FROM attendance_records;
```

Si tout passe, on finalise le rapport et les screenshots.
