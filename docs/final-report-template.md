# Mini-projet Cloud — Gestion d'absence par reconnaissance faciale

## Rapport final

> Modèle à remplir. Remplacer les zones entre crochets `[...]` et insérer les captures.

---

## Page de garde

- **Titre :** Mini-projet Cloud — Gestion d'absence par reconnaissance faciale
- **Cours :** Architecture des services cloud
- **Établissement :** [nom]
- **Année académique :** 2025-2026
- **Équipe :**
  - Imane Akouttif — Démo, preuves et rapport
  - Aziz Benihya — Infrastructure OpenStack
  - Oumaima [nom] — Docker et Kubernetes
- **Date de remise :** [date]
- **Dépôt GitHub :** https://github.com/imane123332/attendance-face-recognition-cloud

---

## Résumé

Ce projet automatise la prise de présence en classe à partir d'une photo de groupe. Le système détecte et identifie les visages, compare les résultats à la liste officielle stockée dans PostgreSQL, puis produit une liste finale avec statut **P** (présent) ou **A** (absent). L'application est déployée selon une architecture de microservices sur OpenStack DevStack, avec Swift pour le stockage objet, Kafka pour les événements et Kubernetes pour l'orchestration des conteneurs.

---

## Table des matières

1. Objectif et périmètre
2. Architecture générale
3. Services et technologies
4. Justification des choix cloud (IaaS / PaaS / SaaS)
5. Déploiement OpenStack DevStack
6. Démonstration et résultats
7. Sécurité et RGPD
8. Conclusion
9. Annexes

---

## 1. Objectif et périmètre

### 1.1 Problème

La prise de présence manuelle est lente et source d'erreurs.

### 1.2 Solution

Automatiser le flux :

```text
photo -> Swift -> Kafka -> reconnaissance faciale -> PostgreSQL -> P/A -> CSV
```

### 1.3 Fonctionnalités livrées

- Interface web de connexion et d'upload.
- Gestion des modules, étudiants et inscriptions.
- Stockage des photos dans OpenStack Swift.
- Reconnaissance faciale avec DeepFace / FaceNet.
- Comparaison avec la liste officielle PostgreSQL.
- Export CSV des présences **P/A**.
- Notifications via Kafka.

---

## 2. Architecture générale

Insérer le schéma d'architecture de `docs/architecture.md`.

```mermaid
flowchart LR
    U[Enseignant] --> F[Frontend]
    F --> A[attendance-service]
    A --> S[(Swift)]
    A --> PG[(PostgreSQL)]
    A --> K[Kafka]
    K --> FR[face-recognition-service]
    FR --> S
    FR --> PG
    K --> N[notification-service]
    A --> R[CSV P/A]
```

### Composants

| Composant | Rôle |
|---|---|
| Frontend | Interface web upload et consultation |
| auth-service | JWT, Keystone, rôles |
| student-service | Étudiants, modules, listes officielles |
| face-recognition-service | Détection et matching des visages |
| attendance-service | Sessions, listes P/A, export CSV |
| notification-service | Notification de fin de traitement |
| PostgreSQL | Données structurées et métadonnées |
| Swift | Photos binaires |
| Kafka | Bus d'événements |

---

## 3. Services et technologies

| Technologie | Utilisation dans le projet |
|---|---|
| OpenStack DevStack | Plateforme cloud |
| Keystone | IAM |
| Nova | VMs |
| Neutron | Réseau privé et security groups |
| Glance | Images VM |
| Swift | Stockage objet des photos |
| Heat | Orchestration infrastructure |
| Docker | Images des microservices |
| Kubernetes / k3s | Orchestration conteneurs |
| PostgreSQL | Base relationnelle |
| Kafka | Messagerie asynchrone |
| FastAPI | API Python |
| DeepFace / FaceNet | Modèle de reconnaissance |
| GitHub Actions | CI/CD |

---

## 4. Justification des choix cloud (IaaS / PaaS / SaaS)

Résumer `docs/justification-cloud.md`.

| Modèle | Élément du projet | Justification |
|---|---|---|
| IaaS | Nova VMs, réseau Neutron, stockage Swift | Contrôle total sur l'OS, le réseau et l'orchestration |
| PaaS | Kubernetes, PostgreSQL géré, GitHub Actions | Déploiement et scaling simplifiés |
| SaaS | GitHub, services de notification | Outils prêts à l'emploi sans gestion infrastructure |

---

## 5. Déploiement OpenStack DevStack

Résumer `docs/deploiement-devstack.md` et `TEAM_DEPLOYMENT_PLAN_3_PEOPLE.md`.

### 5.1 Étapes

1. Installation DevStack avec `infra/devstack/local.conf`.
2. Vérification des services : `openstack service list`.
3. Création du projet `attendance` et de l'utilisateur `attendance-svc`.
4. Création des conteneurs Swift `attendance-photos` et `student-references`.
5. Upload de l'image Glance Ubuntu 22.04.
6. Création du stack Heat `attendance-stack`.
7. Installation de k3s sur les VMs Nova.
8. Push des images Docker vers GHCR.
9. Application des manifests Kubernetes.
10. Validation du flux complet.

### 5.2 Captures

Insérer :

- `docs/screenshots/01-openstack-services.png`
- `docs/screenshots/04-swift-containers.png`
- `docs/screenshots/08-heat-stack.png`
- `docs/screenshots/09-nova-servers.png`
- `docs/screenshots/11-k3s-nodes.png`
- `docs/screenshots/12-k8s-pods.png`
- `docs/screenshots/14-k8s-hpa.png`

---

## 6. Démonstration et résultats

Suivre `docs/e2e-test-checklist.md`.

### 6.1 Données de démo

- 5 étudiants : `S001` à `S005`.
- Module : `CLOUD101`.
- Photos de référence : [nombre].
- Photo de groupe : [description].

### 6.2 Résultats

| Étudiant | Statut attendu | Statut obtenu | Confiance |
|---|---|---|---|
| S001 | P | | |
| S002 | P | | |
| S003 | P | | |
| S004 | A | | |
| S005 | A | | |

### 6.3 Captures

Insérer :

- `docs/screenshots/19-login.png`
- `docs/screenshots/22-reference-photos.png`
- `docs/screenshots/24-group-photo.png`
- `docs/screenshots/26-session-completed.png`
- `docs/screenshots/27-attendance-table.png`
- `docs/screenshots/28-exported-csv.png`

Extrait du CSV exporté :

```csv
student_number,first_name,last_name,status,confidence
S001,Sara,Amrani,P,0.9821
S002,Youssef,El Idrissi,A,
```

Lien vidéo : [lien ou `docs/screenshots/demo-video.mp4`]

---

## 7. Sécurité et RGPD

- Consentement biométrique obligatoire avant upload d'une photo de référence.
- Photos stockées dans Swift (conteneur privé), jamais dans PostgreSQL.
- PostgreSQL contient uniquement les métadonnées : container, object key, checksum, taille.
- Accès restreint via Keystone et JWT.
- Secrets stockés hors du dépôt (`secret.yaml`, `.env`, `deployment-info-private.md` ignorés).
- Droit à l'effacement : suppression des `reference_photos` et des objets Swift associés.

---

## 8. Conclusion

Résumer ce qui a été réalisé, les difficultés rencontrées et les pistes d'amélioration :

- [accomplissements]
- [difficultés]
- [améliorations possibles : Hugging Face direct, monitoring Prometheus/Grafana, optimisation des coûts]

---

## 9. Annexes

- `docs/architecture.md`
- `docs/justification-cloud.md`
- `docs/guide-utilisation.md`
- `docs/deploiement-devstack.md`
- `docs/e2e-test-checklist.md`
- `docs/evidence-checklist.md`
- `TEAM_DEPLOYMENT_PLAN_3_PEOPLE.md`
- Lien dépôt GitHub
