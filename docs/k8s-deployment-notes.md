# Notes de déploiement Kubernetes (Person 2)

Périmètre : images Docker, push GHCR, manifests `infra/k8s/`, overlay de test local, CI (images et déploiement).
Hors périmètre : installation DevStack, Keystone/Swift, stack Heat, photos de démo.

## 1. Images

| Service | Image GHCR | Port |
|---|---|---|
| auth-service | `ghcr.io/imane123332/attendance-auth` | 8001 |
| student-service | `ghcr.io/imane123332/attendance-student` | 8002 |
| face-recognition-service | `ghcr.io/imane123332/attendance-face` | 8003 |
| attendance-service | `ghcr.io/imane123332/attendance-attendance` | 8004 |
| notification-service | `ghcr.io/imane123332/attendance-notification` | 8005 |
| frontend | `ghcr.io/imane123332/attendance-frontend` | 80 |

La CI pousse chaque image avec les tags `:latest` et `:<sha du commit>`.

## 2. Test local (recommandé avant tout déploiement réel)

Prérequis : Docker, `kind`, `kubectl`. Depuis la racine du projet :

```bash
bash scripts/k8s-local-test.sh
```

Le script crée un cluster kind avec ports 80/443 exposés, installe ingress-nginx, construit les 6 images en tag `:local`, les charge dans kind, applique un secret de développement (`secret.example.yaml`, valeurs `change-me`) puis l'overlay `infra/local/`. Il attend les pods et vérifie le routage :

| Requête | Attendu |
|---|---|
| `GET /` | 200 (frontend) |
| `GET /api/auth/auth/me` | 401 ou 403 (routage auth) |
| `GET /api/students` | 401 ou 403 (routage students) |
| `GET /api/sessions` | 401 ou 403 (routage attendance) |

Un **404** signifie que la réécriture d'URL de l'Ingress est fausse. Un **401/403** prouve que la requête atteint le bon service.

Ouvrir l'application : `http://localhost` avec `127.0.0.1 attendance.local` dans `/etc/hosts`, ou en forçant l'en-tête `Host: attendance.local`.

Limites du test local : pas de Keystone (seul `/auth/keystone/validate` l'utilise, pas le démarrage), HPA sans `metrics-server` donc métriques `<unknown>`, le service de reconnaissance télécharge son modèle au premier démarrage et peut prendre plusieurs minutes.

## 3. Déploiement sur le cluster DevStack

Ordre des opérations :

```bash
# a) Namespace et secret réel (une seule fois, jamais commité : infra/k8s/secret.yaml est dans .gitignore)
kubectl apply -f infra/k8s/namespace.yaml
cp infra/k8s/secret.example.yaml infra/k8s/secret.yaml   # remplacer toutes les valeurs change-me
kubectl apply -f infra/k8s/secret.yaml

# b) Keystone externe (Service + Endpoints)
cp infra/k8s/keystone-external.example.yaml infra/k8s/keystone-external.yaml   # remplacer KEYSTONE_HOST_IP
kubectl apply -f infra/k8s/keystone-external.yaml

# c) Application
kubectl apply -k infra/k8s/
kubectl -n attendance get pods,svc,hpa,ingress
```

`kubectl kustomize infra/k8s/` rend les 27 objets sans erreur, validés par kubeconform en mode strict (version base et overlay local).

## 4. Placeholders à remplir

| Placeholder | Fichier | Valeur attendue |
|---|---|---|
| `KEYSTONE_HOST_IP` | `keystone-external.yaml` | IP de la VM Keystone DevStack |
| `OS_USERNAME`, `OS_PASSWORD` | `secret.yaml` | Compte de service Keystone |
| `SWIFT_TEMP_URL_KEY` | `secret.yaml` | Clé temp-url configurée sur Swift |
| `JWT_SECRET`, `POSTGRES_PASSWORD` | `secret.yaml` | Valeurs aléatoires fortes |
| `KUBECONFIG_B64` | Secrets GitHub Actions | Kubeconfig du cluster en base64 |

## 5. Modifications apportées

**Tâche 2 (images et manifests)**
1. Owner GHCR corrigé : `ghcr.io/your-org/...` remplacé par `ghcr.io/imane123332/...`.
2. `secret.example.yaml` retiré de la kustomization, pour ne plus écraser le vrai secret.
3. `imagePullPolicy: Always` sur les services, pour que `:latest` soit bien retiré.
4. Job `deploy` de la CI : image taguée avec le SHA du commit via `kubectl set image`, et `|| true` supprimé.

**Points bloquants traités**
1. **Ingress** : un Ingress par backend, avec réécriture d'URL (regex). `/api/auth/...` vers `/auth/...`, `/api/students`, `/api/modules`, `/api/enrollments`, `/api/official-lists` vers les routes sans préfixe, `/api/sessions` vers `/sessions`. Le frontend sert `/`.
2. **Frontend** : `config.js` utilise `/api` en Kubernetes, et garde les ports directs (`localhost:8001/8002/8004`) quand l'app tourne sur le port 3000 (compose). Le mode compose reste inchangé.
3. **Keystone** : `OS_AUTH_URL` pointe vers le Service interne `keystone`, dont l'IP est définie dans `keystone-external.yaml` (hors kustomization, car l'IP placeholder ferait échouer `apply`).
4. **Base PostgreSQL** : `sql/001_schema.sql` et `002_seed.sql` sont copiés dans `infra/k8s/db-init/` **sans BOM UTF-8** (qui peut faire échouer `psql`) et montés dans `/docker-entrypoint-initdb.d`. Les scripts ne tournent qu'à la première initialisation du volume. Si vous modifiez `sql/`, recopiez les fichiers dans `db-init/`.
5. **CI** : le job `deploy` tourne sur un runner auto-hébergé `[self-hosted, linux]`, situé sur le réseau du cluster.

## 6. Points restants

- **Ports du frontend en compose** : le mode est détecté par `location.port === '3000'`. Si vous changez le port, adaptez `services/frontend/js/config.js`.
- **HPA** : installer `metrics-server` dans le cluster, sinon les métriques restent `<unknown>`.
- **Images GHCR privées** : créer un `imagePullSecret` si les paquets ne sont pas publics.
- **Routes des services** : les routes FastAPI n'ont pas de préfixe `/api`. Si un autre membre les change, l'Ingress doit être mis à jour.

## 7. Preuves à joindre au rapport

- Page GHCR avec les 6 paquets `attendance-*`.
- Sortie de `scripts/k8s-local-test.sh` (pods Ready et codes HTTP de routage).
- Sortie de `kubectl kustomize infra/k8s/` validée.
- CI verte sur `main`.
- Prompts IA utilisés pour le déploiement, à noter dans le rapport comme l'exige le sujet.
