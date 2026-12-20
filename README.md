# Mini-projet Cloud — Gestion d'absence par reconnaissance faciale

Application de gestion d'absence par reconnaissance faciale déployée sur **OpenStack DevStack**, réalisée pour le cours *Architecture des services cloud*.

## Objectif
Automatiser la prise de présence à partir d'une photo des étudiants présents :
1. L'enseignant prend une photo des étudiants présents.
2. La photo est envoyée via l'interface web/mobile.
3. La photo est stockée dans **OpenStack Swift** (stockage objet), jamais dans la base.
4. Le service de reconnaissance faciale identifie les visages (modèle Hugging Face).
5. Le système croise avec la liste officielle en **PostgreSQL**.
6. Génération de la liste finale avec statut **P** (présent) / **A** (absent).

## Architecture (microservices)

![Architecture](docs/images/architecture.png)

| Service | Rôle | Port |
|---|---|---|
| `frontend` | UI web (prise/envoi photo, consultation présences) | 3000 |
| `auth-service` | Authentification, délégation IAM Keystone, JWT applicatif | 8001 |
| `student-service` | CRUD étudiants, modules, inscriptions, listes officielles | 8002 |
| `face-recognition-service` | Détection/embedding/identification des visages (Hugging Face) | 8003 |
| `attendance-service` | Orchestration présence, comparaison liste officielle, export P/A | 8004 |
| `notification-service` | Notifications (email/webhook) sur résultat de présence | 8005 |

### Flux événementiel (Kafka)
Topics :
- `attendance.photo.uploaded` — photo déposée dans Swift (produit par `attendance-service`)
- `attendance.face.recognized` — visages identifiés (produit par `face-recognition-service`)
- `attendance.sheet.generated` — feuille de présence générée (produit par `attendance-service`)

Flux :
`Frontend -> attendance-service (upload) -> Swift (objet) + PostgreSQL (métadonnées) -> Kafka(attendance.photo.uploaded) -> face-recognition-service -> Kafka(attendance.face.recognized) -> attendance-service (comparaison liste officielle PostgreSQL) -> PostgreSQL (présences P/A) -> Kafka(attendance.sheet.generated) -> notification-service`

## Stack technique
- **Cloud**: OpenStack DevStack (Keystone, Nova, Neutron, Glance, Swift, Heat)
- **Backend**: Python 3.11, FastAPI
- **DB**: PostgreSQL 16 (données structurées uniquement)
- **Stockage objet**: OpenStack Swift (photos + photos de référence)
- **Messagerie**: Apache Kafka (+ Zookeeper)
- **ML** : deux modèles pré-entraînés téléchargés depuis **huggingface.co** avec `huggingface_hub` et exécutés par OpenCV (ONNX, CPU, sans TensorFlow) :
  - détection : [`opencv/face_detection_yunet`](https://huggingface.co/opencv/face_detection_yunet) (visages + 5 points du visage, licence MIT) ;
  - reconnaissance : [`opencv/face_recognition_sface`](https://huggingface.co/opencv/face_recognition_sface) (vecteur de 128 dimensions, 99,4 % sur LFW, licence Apache-2.0).
- **Conteneurs**: Docker, Docker Compose (dev), Kubernetes (déploiement)
- **IaC**: Heat (orchestration OpenStack)
- **CI/CD**: GitHub Actions
- **Observabilité** : Prometheus + Alertmanager (métriques, alertes), Loki + Grafana Alloy (logs), OpenTelemetry + Jaeger (traces), Grafana (tableau de bord). Voir [infra/monitoring/README.md](infra/monitoring/README.md)

> Note : les modèles sont paramétrables (`HF_DETECTOR_REPO`, `HF_RECOGNIZER_REPO`, `HF_REVISION`...). Ils sont téléchargés au build de l'image Docker, qui fonctionne donc sans accès à huggingface.co. L'ancien moteur DeepFace/Facenet reste disponible : `FACE_ENGINE=deepface`, avec une image construite par `--build-arg WITH_DEEPFACE=true`.

## Arborescence
```
.
├── services/
│   ├── auth-service/
│   ├── student-service/
│   ├── face-recognition-service/
│   ├── attendance-service/
│   ├── notification-service/
│   └── frontend/
├── infra/
│   ├── devstack/          # local.conf, notes de déploiement
│   ├── heat/              # templates HOT
│   └── k8s/               # manifests Kubernetes
├── sql/                   # schéma PostgreSQL
├── docs/                  # architecture, justification cloud
├── scripts/               # scripts de démo / seed
├── docker-compose.yml     # environnement local complet
└── .github/workflows/     # CI/CD
```

## Démarrage rapide (local, hors DevStack)
Prérequis : Docker + Docker Compose.

```bash
cp .env.example .env
docker compose up --build -d
# initialiser la base
docker compose exec postgres psql -U attendance -d attendance -f /docker-entrypoint-initdb.d/001_schema.sql
```

- Frontend : http://localhost:3000
- Attendance API : http://localhost:8004/docs
- Student API : http://localhost:8002/docs
- Auth API : http://localhost:8001/docs

## Démarrage sur OpenStack DevStack
Voir [docs/deploiement-devstack.md](docs/deploiement-devstack.md) et [infra/devstack/local.conf](infra/devstack/local.conf).

Résumé :
1. Déployer DevStack avec Swift activé (`enable_service s-proxy s-object s-container s-account`).
2. Construire/pousser les images Docker vers un registre.
3. Créer l'infra avec Heat (`infra/heat/stack.yaml`) ou provisionner les VM Nova.
4. Déployer les manifests K8s (`infra/k8s/`).
5. Configurer les secrets (Keystone credentials, DB, Kafka) via Kubernetes Secrets.

## Flux de démonstration (end-to-end)
1. L'admin importe la liste officielle (CSV/JSON) via `student-service` (stockée en PostgreSQL).
2. Les photos de référence des étudiants sont uploadées -> stockées dans Swift (`container: student-references`), métadonnées en PostgreSQL.
3. L'enseignant s'authentifie (Keystone/JWT) et envoie une photo de groupe via le frontend.
4. `attendance-service` stocke la photo dans Swift (`container: attendance-photos`), crée une entrée `attendance_sessions` + `photo_objects` en PostgreSQL, publie `attendance.photo.uploaded` dans Kafka.
5. `face-recognition-service` consomme l'événement, télécharge la photo depuis Swift, détecte les visages, calcule les embeddings, compare aux embeddings de référence (PostgreSQL + objets Swift), publie `attendance.face.recognized`.
6. `attendance-service` consomme le résultat, compare à la liste officielle du module/séance, écrit les lignes `attendance_records` (P/A) en PostgreSQL, publie `attendance.sheet.generated`.
7. `notification-service` consomme et notifie l'enseignant.
8. L'enseignant consulte/exporte la liste (CSV/PDF) depuis le frontend.

## Sécurité (résumé)
- IAM : Keystone (auth centrale), rôles `admin`/`teacher`/`student`.
- Secrets : Kubernetes Secrets / variables d'env injectées, jamais en dur.
- Chiffrement en transit : TLS (Ingress) ; en repos : Swift server-side encryption + chiffrement disque volumes.
- RGPD : consentement exigé, droit d'accès (export JSON), droit à l'effacement (suppression Swift + DB), purge automatique des photos de séance, correction manuelle P/A tracée, journal d'audit. Voir [docs/securite-rgpd.md](docs/securite-rgpd.md).
- Rétention Swift : chaque photo reçoit `X-Delete-After` (durée lue sur le conteneur créé par Terraform). Pour tester avec un vrai Swift en local : `docker compose -f docker-compose.yml -f docker-compose.swift.yml up -d`.
- Données biométriques : embeddings/ références traités comme données sensibles, accès restreint par rôle.

## Livrables
- [x] Application fonctionnelle (stack docker-compose + services)
- [x] Schéma d'architecture cloud ([docs/images/architecture.png](docs/images/architecture.png), détails dans `docs/architecture.md`)
- [x] Rapport du mini-projet ([docs/rapport/rapport.md](docs/rapport/rapport.md)) avec les prompts IA ([docs/prompts-ia.md](docs/prompts-ia.md))
- [x] Présentation de soutenance ([docs/rapport/Presentation_Soutenance.pptx](docs/rapport/Presentation_Soutenance.pptx)) et déroulé de la vidéo ([docs/rapport/plan-video.md](docs/rapport/plan-video.md))
- [x] Infrastructure as Code : Terraform (Keystone + conteneurs Swift) dans `infra/terraform/`, Heat dans `infra/heat/`
- [x] Documentation technique (`docs/justification-cloud.md`)
- [x] Guide d'utilisation / démo (`docs/guide-utilisation.md`)
- [x] Manifests DevStack/Heat/K8s (`infra/`)
- [x] Pipeline CI/CD (`.github/workflows/ci.yml`) : lint, tests par service sur PostgreSQL, test de bout en bout, images + Trivy, déploiement DevStack ([docs/ci-cd.md](docs/ci-cd.md)). Tests en local : `scripts/run-tests.sh`

## Licence
Projet pédagogique.
