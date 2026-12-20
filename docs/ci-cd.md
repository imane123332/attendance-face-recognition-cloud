# Tests et CI/CD

## 1. La pipeline (`.github/workflows/ci.yml`)

```
push / pull request
   │
   ├─ lint ──► tests (x5 services, en parallèle) ──► e2e ──► images (x6) ──► deploy
   │                                                          build + Trivy     DevStack k3s
   │                                                          push ghcr.io      (main seulement)
```

| Job | Ce qu'il vérifie | Quand |
|---|---|---|
| **lint** | erreurs Python bloquantes (ruff), les 3 fichiers docker compose, les manifests Kubernetes (`kubectl kustomize` + kubeconform), les règles d'alerte Prometheus (promtool), les scripts shell (shellcheck) | toujours |
| **tests** | un job par microservice : tests unitaires et tests d'API sur un **vrai PostgreSQL** (conteneur de service), avec couverture de code. Pour le service de reconnaissance, le vrai modèle Hugging Face est aussi testé (même personne / personnes différentes) | toujours |
| **e2e** | toute la pile docker-compose (Kafka, PostgreSQL, 5 microservices, modèles HF) : photos de référence → liste officielle → photo de groupe → **feuille P/A attendue** (S001 P, S002 P, S003 A) → export CSV | toujours |
| **images** | build des 6 images et scan de vulnérabilités **Trivy** (CRITICAL/HIGH, informatif). Push sur `ghcr.io/<owner>/attendance-*`, tagué avec le commit (et `latest`) | push sur `main`, ou tag `v*` |
| **deploy** | `kubectl apply -k infra/k8s/` avec les images **du commit testé**, attente du rollout, test de santé dans le cluster | push sur `main`, si le secret `KUBECONFIG_B64` existe |

Une image n'est publiée que si le lint, les tests et le scénario de bout en bout ont réussi. Une
version n'est déployée que si son image est publiée. Le déploiement utilise le tag du commit, jamais
`latest` : on sait exactement quelle version tourne, et on revient en arrière en redéployant un
ancien commit.

## 2. Lancer les tests sur sa machine

Chaque microservice a son propre paquet Python `app` : les tests d'un service tournent donc dans un
processus à part.

```bash
docker run -d --name pg-test -p 5432:5432 -e POSTGRES_USER=attendance -e POSTGRES_PASSWORD=attendance_pwd -e POSTGRES_DB=attendance_test postgres:16
```
```bash
pip install -r services/student-service/requirements.txt pytest
```
```bash
scripts/run-tests.sh student-service
```

Sans PostgreSQL, les tests d'intégration sont ignorés : seuls les tests unitaires tournent.

Test de bout en bout, sur la pile locale :
```bash
docker compose up -d --build
```
```bash
pip install pytest httpx opencv-python-headless numpy
```
```bash
E2E=1 python -m pytest -q tests/e2e
```

| Dossier | Contenu |
|---|---|
| `tests/auth-service/` | connexion, verrouillage anti force brute, création de compte réservée à l'admin, Keystone (rôles, projet, provisioning), métriques et logs |
| `tests/student-service/` | droits par rôle, consentement, retrait du consentement, export RGPD, effacement (Swift + base), liste officielle, purge des références, `X-Delete-After` |
| `tests/attendance-service/` | création de séance et événement Kafka, calcul P/A (inscrits ou liste officielle), correction manuelle non écrasée par un rejeu, export CSV, purge des photos |
| `tests/face-recognition-service/` | distance cosinus, matching, cache des vecteurs par modèle, vrai modèle HF |
| `tests/notification-service/` | e-mail et webhook sans fuite du contexte de trace, SMTP en panne non bloquant |
| `tests/e2e/` | scénario complet sur la pile qui tourne |

Les photos de test viennent du jeu de données public de `serengil/deepface` (licence MIT). Elles
sont téléchargées pendant les tests, à un commit fixé, et ne sont jamais stockées dans ce dépôt.

## 3. Activer le déploiement vers DevStack

Le cluster k3s créé par Heat est sur le réseau privé de DevStack : un runner GitHub hébergé ne peut
pas l'atteindre. On installe donc un **runner auto-hébergé** sur la machine DevStack.

1. GitHub → Settings → Actions → Runners → **New self-hosted runner** (Linux). Suivre les commandes
   affichées sur la machine DevStack.
2. Settings → Secrets and variables → Actions :
   - **secret** `KUBECONFIG_B64` : le kubeconfig du cluster encodé en base64 ; par exemple
     `base64 -w0 ~/.kube/attendance-k3s.yaml`, le fichier écrit par `infra/devstack/scripts/04-k3s-kubeconfig.sh` ;
   - **variable** `DEPLOY_RUNNER` = `self-hosted`.
3. Settings → Environments → `devstack` : on peut y ajouter une **approbation manuelle** avant
   chaque déploiement.
4. Les images ghcr.io sont **privées** par défaut. Deux possibilités :
   - les rendre publiques (Package settings → Change visibility) ;
   - créer un secret de pull dans le namespace :
     `kubectl -n attendance create secret docker-registry ghcr --docker-server=ghcr.io --docker-username=<user> --docker-password=<token read:packages>`,
     et l'ajouter en `imagePullSecrets` aux Deployments.

Tant que `KUBECONFIG_B64` n'existe pas, le job **deploy** se termine sans rien faire : la pipeline
reste verte.

> ⚠️ `infra/k8s/kustomization.yaml` inclut `secret.example.yaml`. Avant de déployer avec la CI,
> remplacer ce fichier par le vrai Secret, créé à la main dans le cluster et retiré de la liste des
> ressources. Sinon, chaque déploiement remet les valeurs d'exemple.
