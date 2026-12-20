# Architecture Cloud — Gestion d'absence par reconnaissance faciale

## 1. Vue d'ensemble

L'application est une plateforme microservices déployée sur **OpenStack DevStack**. Elle automatise la prise de présence à partir d'une photo de groupe, en utilisant un modèle de reconnaissance faciale, un stockage objet Swift et une base PostgreSQL.

## 2. Schéma d'architecture (logique)

```mermaid
flowchart TB
    subgraph Client
      T[Enseignant / Admin\nNavigateur Web]
    end

    subgraph Ingress[Ingress / Load Balancer]
      LB[NGINX Ingress / LB Neutron]
    end

    subgraph K8S[Kubernetes Cluster sur Nova]
      FE[Frontend Web\nNginx]
      AUTH[Auth Service\nFastAPI]
      STU[Student Service\nFastAPI]
      ATT[Attendance Service\nFastAPI]
      FACE[Face Recognition Service\nFastAPI + Worker Kafka]
      NOTIF[Notification Service\nWorker Kafka]
    end

    subgraph Data[Couche Données]
      PG[(PostgreSQL\nDonnées structurées)]
      SWIFT[(OpenStack Swift\nStockage objet\nPhotos)]
      KAFKA[(Kafka\nBus d'événements)]
    end

    subgraph OpenStack[OpenStack DevStack]
      KEY[Keystone\nIAM]
      NOVA[Nova\nVMs]
      NEUTRON[Neutron\nRéseau]
      GLANCE[Glance\nImages]
      HEAT[Heat\nOrchestration]
      SWIFTSVC[Swift\nObject Store]
    end

    subgraph Obs[Observabilité]
      PROM[Prometheus]
      GRAF[Grafana]
      LOKI[Loki / Logs]
    end

    T -->|HTTPS| LB
    LB --> FE
    LB --> AUTH
    LB --> STU
    LB --> ATT

    FE --> AUTH
    FE --> STU
    FE --> ATT

    AUTH -->|Validation identité / rôles| KEY
    AUTH --> PG
    STU --> PG
    STU -->|Upload/Read photos référence| SWIFT
    ATT --> PG
    ATT -->|Upload photo séance| SWIFT
    ATT -->|Produce photo.uploaded| KAFKA
    FACE -->|Consume photo.uploaded| KAFKA
    FACE -->|Read photo + refs| SWIFT
    FACE -->|Read/Write embeddings metadata| PG
    FACE -->|Produce face.recognized| KAFKA
    ATT -->|Consume face.recognized| KAFKA
    ATT -->|Write P/A records| PG
    ATT -->|Produce sheet.generated| KAFKA
    NOTIF -->|Consume sheet.generated| KAFKA

    K8S -. runs on .-> NOVA
    SWIFT -. service .-> SWIFTSVC
    HEAT -. provisionne .-> NOVA
    HEAT -. provisionne .-> NEUTRON

    AUTH --> PROM
    STU --> PROM
    ATT --> PROM
    FACE --> PROM
    PROM --> GRAF
```

## 3. Flux métier (séquence)

```mermaid
sequenceDiagram
    autonumber
    participant E as Enseignant (Web)
    participant ATT as Attendance Service
    participant SW as OpenStack Swift
    participant PG as PostgreSQL
    participant K as Kafka
    participant FR as Face Recognition Service
    participant N as Notification Service

    E->>ATT: POST /sessions (photo + module + date + liste officielle)
    ATT->>SW: PUT object (attendance-photos/{module}/{session}/{uuid}.jpg)
    SW-->>ATT: 201 Created (etag)
    ATT->>PG: INSERT attendance_sessions + photo_objects (métadonnées)
    ATT->>K: Publish attendance.photo.uploaded
    ATT-->>E: 202 {session_id, status=PROCESSING}

    K-->>FR: Consume attendance.photo.uploaded
    FR->>SW: GET photo de séance
    FR->>PG: SELECT students + reference_photos (module)
    FR->>SW: GET photos de référence
    FR->>FR: Détection visages + embeddings + matching
    FR->>PG: UPDATE reference_photos.embedding (cache)
    FR->>K: Publish attendance.face.recognized (recognized_student_ids)

    K-->>ATT: Consume attendance.face.recognized
    ATT->>PG: SELECT liste officielle / inscrits
    ATT->>PG: INSERT attendance_records (P/A) + recognition_results
    ATT->>PG: UPDATE attendance_sessions status=COMPLETED
    ATT->>K: Publish attendance.sheet.generated

    K-->>N: Consume attendance.sheet.generated
    N-->>E: Notification (email/webhook/log)

    E->>ATT: GET /sessions/{id}/records
    ATT->>PG: SELECT attendance_records
    ATT-->>E: Liste P/A
    E->>ATT: GET /sessions/{id}/export.csv
    ATT-->>E: CSV P/A
```

## 4. Composants et responsabilités

| Composant | Responsabilité | Tech | Stockage |
|---|---|---|---|
| Frontend | UI enseignant/admin, upload photo, consultation/export | HTML/JS + Nginx | Stateless |
| Auth Service | Login, JWT, validation Keystone, RBAC | FastAPI | PostgreSQL (users) |
| Student Service | Étudiants, modules, inscriptions, listes officielles, upload photo référence | FastAPI | PostgreSQL + Swift |
| Attendance Service | Création session, upload photo séance, orchestration, calcul P/A, export CSV | FastAPI + Kafka consumer | PostgreSQL + Swift |
| Face Recognition Service | Consommation événement, détection/embedding/matching | FastAPI + modèles Hugging Face (YuNet + SFace, OpenCV) + Kafka consumer | Swift (lecture) + PostgreSQL (cache embeddings) |
| Notification Service | Notification fin de traitement | FastAPI + Kafka consumer | Stateless |
| PostgreSQL | Données structurées, métadonnées, audit | PostgreSQL 16 | Volume block (Cinder/Nova) |
| Swift | Photos de groupe et photos de référence (objets binaires) | OpenStack Swift | Object store distribué |
| Kafka | Découplage asynchrone, absorption pics | Kafka + Zookeeper | Volumes |

## 5. Modèle de données (PostgreSQL)

Tables principales : `users`, `students`, `modules`, `enrollments`, `reference_photos`, `official_lists`, `official_list_items`, `attendance_sessions`, `photo_objects`, `recognition_results`, `attendance_records`, `audit_logs`.

Principe clé : **les images ne sont jamais stockées en BLOB dans PostgreSQL**. PostgreSQL ne conserve que les métadonnées (container Swift, object key, checksum, taille, content-type) et les références métier.

## 6. Mapping OpenStack DevStack

| Besoin | Service OpenStack | Usage dans le projet |
|---|---|---|
| Identité / IAM | Keystone | Authentification, rôles, tokens ; validation côté `auth-service` |
| Calcul | Nova | VMs pour nœuds K8s / DB / services |
| Réseau | Neutron | Réseau privé, sous-réseau, router, floating IP, security groups |
| Images | Glance | Image Ubuntu/cloud image pour les VM |
| Stockage objet | Swift | Conteneurs `attendance-photos` et `student-references` |
| Orchestration | Heat | Template HOT pour provisionner réseau + VMs |
| (Optionnel) Block storage | Cinder | Volumes persistants PostgreSQL |

## 7. Déploiement

- **Dev local** : `docker-compose.yml` (tous services + Postgres + Kafka + MailHog).
- **DevStack** : Heat crée l'infra Nova/Neutron ; K8s déployé sur les VMs ; manifests `infra/k8s/` appliqués.
- **CI/CD** : GitHub Actions build/test, build images, push registre, déploiement (kubectl/helm).

## 8. Sécurité & RGPD (résumé)

- Auth centralisée Keystone + JWT applicatif, RBAC (admin/teacher/student).
- TLS en transit (Ingress), chiffrement au repos (Swift SSE / disque).
- Données biométriques = données sensibles : consentement (`consent_biometric`), finalité limitée, minimisation.
- Droit à l'effacement : suppression références Swift + métadonnées/embeddings DB.
- Audit log des actions sensibles ; purge automatique des photos de séance (rétention).
- Détails et matrice des rôles : [securite-rgpd.md](securite-rgpd.md).
- Secrets via Kubernetes Secrets / variables d'environnement, jamais dans le code.
