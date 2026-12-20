# Justification des choix Cloud — Concepts intégrés

Ce document justifie les choix d'architecture et l'intégration des concepts exigés par l'énoncé.

## 1. Architecture microservices

L'application est décomposée en services indépendants, chacun avec une responsabilité unique :

- **auth-service** : identité applicative, émission JWT, délégation à Keystone.
- **student-service** : référentiel étudiants/modules/inscriptions/listes officielles, gestion des photos de référence.
- **face-recognition-service** : traitement ML (détection, embeddings, matching), consommateur Kafka.
- **attendance-service** : orchestration du flux de présence, comparaison liste officielle, génération P/A, export.
- **notification-service** : notifications asynchrones.
- **frontend** : interface web.

**Justification** : séparation des responsabilités, déploiement indépendant, mise à l'échelle ciblée (le service de reconnaissance faciale peut scaler sans impacter les autres), tolérance aux pannes (un service down n'empêche pas tout le système), facilité de maintenance.

## 2. OpenStack DevStack comme socle cloud

| Service | Rôle | Justification |
|---|---|---|
| **Keystone** | Identity / IAM | Point central d'authentification et de gestion des rôles/projets. Évite une gestion d'identité ad hoc et répond à l'exigence IAM cloud. |
| **Nova** | Compute (VMs) | Héberge les nœuds Kubernetes et/ou les services. Fournit le calcul IaaS. |
| **Neutron** | Réseau | Isole l'application dans un réseau privé, gère sous-réseaux, routeur, floating IPs, security groups (pare-feu). |
| **Glance** | Images | Stocke l'image OS (Ubuntu) utilisée pour bootstraper les VM Nova. |
| **Swift** | Stockage objet | Stocke les photos (objets binaires) de façon durable, scalable et accessible via API HTTP. C'est l'équivalent Blob Storage exigé. |
| **Heat** | Orchestration | Décrit l'infrastructure en template (IaC) : réseau, ports, SG, instances. Reproductible et versionné. |

Le fichier `infra/devstack/local.conf` active Swift et Heat. Le template `infra/heat/stack.yaml` provisionne l'infra.

## 3. Conteneurisation et orchestration (Docker + Kubernetes)

- **Docker** : chaque microservice a son `Dockerfile`. Image immuable, portable, même comportement en dev/prod.
- **Docker Compose** : environnement local complet (Postgres, Kafka, services, frontend, MailHog) pour développement/démo.
- **Kubernetes** : déploiement cible sur DevStack (manifests `infra/k8s/`). Apporte :
  - **Scalabilité horizontale** : `replicas` + HPA.
  - **Haute disponibilité** : plusieurs replicas, `readinessProbe`/`livenessProbe`, redémarrage automatique.
  - **Rolling updates** : mises à jour sans interruption.
  - **Isolation** : namespace `attendance`, ConfigMaps/Secrets.
  - **Service discovery** : DNS interne (`auth-service:8001`, etc.).

## 4. IaaS / PaaS / SaaS — justification

| Composant | Modèle | Justification |
|---|---|---|
| Nova/Neutron/Glance/Swift (DevStack) | **IaaS** | L'équipe contrôle les VM, le réseau, les images et le stockage objet. Flexibilité maximale pour installer K8s et les services. |
| Kubernetes (sur les VM) | **PaaS** (ou CaaS) | Fournit une plateforme d'exécution des conteneurs : scheduling, scaling, self-healing, sans gérer chaque VM manuellement pour chaque service. |
| PostgreSQL / Kafka déployés en conteneurs | **PaaS-like** (self-managed) sur IaaS | On exploite des images/services prêts à déployer ; en production on pourrait choisir un DBaaS/Kafka managé. |
| Frontend web d'absence | **SaaS** (du point de vue utilisateur final) | L'enseignant utilise l'application via navigateur, sans installer ni gérer l'infrastructure. |
| Keystone (Identity) | **SaaS/IAM service** côté plateforme | Service d'identité consommé via API. |

## 5. Stockage objet OpenStack Swift

- **Conteneurs** : `attendance-photos` (photos de séance) et `student-references` (photos de référence).
- **Pourquoi Swift** : adapté aux objets binaires volumineux (images), scalable, durable, accès HTTP API, métadonnées par objet, pas de surcharge sur la DB relationnelle.
- **Ce qui est stocké** : uniquement les fichiers image (JPEG/PNG).
- **Ce qui N'est PAS dans Swift** : données structurées (étudiants, présences, listes) -> PostgreSQL.
- **Sécurité** : conteneurs privés (ACL), accès via credentials Keystone/service, chiffrement au repos côté Swift (SSE/config DevStack), URLs temporaires possibles (TempURL) pour accès contrôlé.
- **Rétention** : politique configurable (suppression après N jours / après fin d'année académique) pour limiter les données biométriques (RGPD). Les objets peuvent être supprimés par le service lors de l'exercice du droit à l'effacement.
- **Implémentation** : `storage.py` abstrait Swift/local. En prod DevStack, `STORAGE_BACKEND=swift` + credentials Keystone.

## 6. Base de données PostgreSQL

PostgreSQL stocke uniquement les données structurées :
- référentiel : `users`, `students`, `modules`, `enrollments`;
- photos : `reference_photos`, `photo_objects` (métadonnées + clé Swift, **pas le binaire**);
- listes officielles : `official_lists`, `official_list_items`;
- présence : `attendance_sessions`, `recognition_results`, `attendance_records`;
- audit : `audit_logs`.

**Justification** : intégrité référentielle (FK), transactions ACID, requêtes SQL pour croiser liste officielle / reconnus / inscrits, indexation, contraintes (P/A, unicité). Remplace toute base NoSQL comme demandé.

## 7. Messagerie événementielle avec Kafka

Topics :
- `attendance.photo.uploaded` : déclenche la reconnaissance (producteur: attendance-service, consommateur: face-recognition-service).
- `attendance.face.recognized` : transporte les résultats de matching (producteur: face-recognition-service, consommateur: attendance-service).
- `attendance.sheet.generated` : déclenche la notification (producteur: attendance-service, consommateur: notification-service).

**Justification** :
- **Découplage** : l'upload ne dépend pas du temps de traitement ML.
- **Absorption des pics** : plusieurs photos/séances peuvent être déposées; Kafka bufferise.
- **Résilience** : si le service face est temporairement down, les messages restent dans le topic.
- **Scalabilité** : plusieurs consommateurs dans un consumer group pour paralléliser.
- **Traçabilité** : événements rejouables (offsets).

## 8. Élasticité et autoscaling

- **HPA Kubernetes** sur `face-recognition-service` (CPU/mémoire, min 2, max 10) : c'est le service le plus coûteux (ML) et le plus sujet aux pics (fin de cours, plusieurs séances).
- **HPA** sur `attendance-service` (min 2, max 6).
- **Métriques** : Prometheus collecte CPU/mémoire et métriques applicatives; HPA utilise metrics-server.
- **Côté infra** : sur DevStack/OpenStack, on peut ajouter des workers Nova (Heat stack update) ou utiliser Magnum pour autoscaling de cluster (option d'extension).

## 9. Haute disponibilité et tolérance aux pannes

- **Replicas >= 2** pour les services critiques (auth, student, attendance, face, frontend).
- **Kubernetes** : restart automatique, readiness/liveness probes, rolling updates.
- **PostgreSQL** : en production, réplication primary/standby (ou Patroni/CNPG). Le manifeste fourni est single-instance pour la démo; l'architecture prévoit la réplication.
- **Kafka** : en production, multi-broker + replication factor > 1. Démo single-broker.
- **Swift** : conçu pour la durabilité via réplication/ring (config DevStack simplifiée en lab).
- **Load balancing** : Service K8s + Ingress NGINX ; Neutron LBaaS/Octavia possible côté OpenStack.
- **Découplage Kafka** : masque les pannes temporaires des consommateurs.

## 10. Sécurité cloud

- **IAM** : Keystone comme source d'identité; mapping rôles Keystone -> rôles applicatifs (admin/teacher/student). JWT applicatif court (exp).
- **Secrets** : Kubernetes Secrets, variables d'environnement injectées, `.env` non commité (seulement `.env.example`).
- **Chiffrement en transit** : HTTPS/TLS à l'Ingress (cert-manager en prod) ; communication interne cluster.
- **Chiffrement au repos** : Swift SSE, volumes chiffrés (Cinder/LUKS selon config), DB sur volume protégé.
- **RGPD / biométrie** :
  - consentement explicite (`consent_biometric`, `consent_at`);
  - finalité limitée (présence au cours);
  - minimisation (embeddings nécessaires au matching, pas de conservation inutile);
  - rétention appliquée par le code : durée définie dans Terraform (métadonnée du conteneur), purge applicative + `X-Delete-After` posé par l'application sur chaque objet Swift (suppression par Swift même si l'application est arrêtée);
  - droit d'accès (`GET /students/{id}/data-export`) et à l'effacement (`DELETE /students/{id}` : objet Swift + lignes DB + embedding);
  - correction manuelle P/A tracée, audit (`audit_logs`) sans donnée personnelle.
  - Détails : `docs/securite-rgpd.md`.
- **Réseau** : Security Groups Neutron (SSH/HTTP/HTTPS uniquement), réseau privé.
- **Moindre privilège** : comptes de service distincts, RBAC K8s.

## 11. Observabilité

Mise en œuvre complète, détaillée dans `infra/monitoring/README.md` :

- **Logs centralisés** : chaque service écrit des logs JSON (`service`, `level`, `session_id`,
  `trace_id`). Grafana Alloy les collecte et les envoie à **Loki** (rétention 7 jours). Le
  `session_id` permet de suivre une séance dans tous les services.
- **Métriques** : endpoint `/metrics` (Prometheus) dans chaque service. Métriques HTTP (débit,
  latence p95, erreurs 5xx ; la route est le modèle `/sessions/{session_id}`, pour éviter
  l'explosion du nombre de séries) et **métriques métier** : séances, feuilles P/A,
  présents/absents, durée photo → P/A, temps de reconnaissance, visages reconnus, messages Kafka.
- **Traces** : OpenTelemetry → **Jaeger**. Le contexte de trace est propagé dans les messages
  Kafka, donc une seule trace couvre le flux asynchrone photo → reconnaissance → P/A → notification.
- **Alertes** : règles Prometheus (service injoignable, erreurs 5xx, modèles non chargés,
  erreurs Kafka, séance en échec, reconnaissance lente) envoyées par **Alertmanager** (e-mail).
- **Tableau de bord Grafana** provisionné : tuiles métier, état des services, trafic,
  reconnaissance, Kafka, logs filtrables par séance.

**Justification** : dans une architecture microservices et événementielle, une requête traverse
plusieurs services de façon asynchrone. Sans logs corrélés ni traces distribuées, il est
impossible de savoir où une photo s'est bloquée. Les métriques alimentent aussi l'autoscaling
(HPA) et le dimensionnement (optimisation des coûts).

## 12. CI/CD

Pipeline GitHub Actions (`.github/workflows/ci.yml`) :
1. **Lint** : erreurs Python (ruff), docker compose, manifests Kubernetes (kubeconform), règles Prometheus (promtool), scripts shell (shellcheck).
2. **Tests** : un job par microservice, tests unitaires et d'API sur un vrai PostgreSQL, couverture de code ; vrai modèle Hugging Face pour la reconnaissance.
3. **E2E** : toute la pile docker-compose, photo de groupe → feuille P/A attendue.
4. **Images** : build, scan de vulnérabilités Trivy, push sur GHCR (tag = commit) pour `main` et les tags `v*`.
5. **Deploy** : `kubectl apply -k infra/k8s/` sur le k3s de DevStack avec les images du commit testé, via un runner auto-hébergé.

Détails : `docs/ci-cd.md`.

**Justification** : reproductibilité, réduction des erreurs manuelles, traçabilité des déploiements.

## 13. Optimisation des coûts et des ressources

- **Autoscaling** : scale down hors pics (nuits/week-ends) -> moins de ressources.
- **Dimensionnement** : requests/limits K8s adaptés (face service plus gourmand, frontend léger).
- **Swift lifecycle/rétention** : suppression automatique des photos anciennes (ex. 90 jours ou fin semestre) pour réduire stockage.
- **Stockage objet vs bloc** : Swift moins coûteux/adapté pour images que volumes bloc ou BLOB DB.
- **Kafka** : rétention des topics limitée.
- **Images Docker** : bases slim, couches optimisées.
- **DevStack/lab** : single-node possible; prod: dimensionner selon nombre d'étudiants/séances.

## 14. Modèle de reconnaissance faciale (Hugging Face)

L'énoncé demande un modèle de reconnaissance faciale extrait de huggingface.co. Le service
`face-recognition-service` utilise deux modèles pré-entraînés publiés par OpenCV sur Hugging Face :

| Étape | Modèle Hugging Face | Rôle | Licence |
|---|---|---|---|
| Détection | `opencv/face_detection_yunet` (`face_detection_yunet_2023mar.onnx`) | trouve chaque visage et 5 points du visage (yeux, nez, coins de la bouche) | MIT |
| Reconnaissance | `opencv/face_recognition_sface` (`face_recognition_sface_2021dec.onnx`) | aligne le visage (112×112) et calcule un vecteur de 128 dimensions | Apache-2.0 |

**Fonctionnement** : chaque visage de la photo de groupe est comparé aux vecteurs des photos
de référence des étudiants inscrits, par distance cosinus. En dessous du seuil (0,637,
valeur de référence d'OpenCV pour SFace), l'étudiant est reconnu présent.

**Mesures sur les images de test de la bibliothèque DeepFace** :

| Comparaison | Distance cosinus |
|---|---|
| même personne (2 paires) | 0,24 – 0,30 |
| personnes différentes (3 paires) | 0,76 – 0,97 |

**Justification du choix** :
- **Coût / ressources** : ONNX exécuté par OpenCV, sur CPU, sans TensorFlow ni GPU. L'image
  Docker fait environ 0,7 Go, contre plus de 2 Go avec TensorFlow, ce qui accélère le scaling
  horizontal (HPA) : un nouveau pod démarre plus vite.
- **Cloud / hors ligne** : les modèles sont téléchargés depuis Hugging Face au build de l'image
  (`python -m app.face_engine`). Les VM DevStack n'ont donc pas besoin d'accéder à Internet.
- **Traçabilité** : le dépôt, le fichier et la révision du modèle sont configurables
  (`HF_REVISION` peut fixer un commit précis). Chaque vecteur de référence est stocké en
  PostgreSQL avec l'identifiant du modèle qui l'a calculé : si le modèle change, les vecteurs
  sont recalculés au lieu d'être comparés par erreur.
- **RGPD** : seuls les vecteurs (pas les images) sont en base ; les photos restent dans Swift.
- **Réversibilité** : l'ancien moteur DeepFace/Facenet reste disponible (`FACE_ENGINE=deepface`).
