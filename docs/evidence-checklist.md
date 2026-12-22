# Checklist des preuves / screenshots

Toutes les captures sont à mettre dans :

```text
docs/screenshots/
```

Nom recommandé : `NN-description.png` (ordre croissant).

## Qui prend quoi et quand

| Personne | Captures responsables | Moment |
|---|---|---|
| **Aziz (P1)** | OpenStack, Keystone, Swift, Glance, Heat, Nova, Neutron, nœuds k3s (section A) | Dès que son infra est prête |
| **Oumaima (P2)** | GHCR, pods/services/HPA/Ingress, logs conteneurs (section B) | Dès que ses manifests sont appliqués |
| **Imane (P3)** | Interface web, flux de démo, tableau P/A, CSV, PostgreSQL (sections C et D) | Répétiteur local maintenant, puis **captures officielles sur DevStack à l’intégration finale** |

Les captures locales servent de sauvegarde. Les captures utilisées dans le rapport doivent venir du déploiement cloud final si celui-ci est disponible.

---

## A. OpenStack / DevStack — Personne 1

| # | Capture | Commande / écran | Fichier |
|---|---|---|---|
| 1 | Services OpenStack | `openstack service list` | `01-openstack-services.png` |
| 2 | Endpoints | `openstack endpoint list` | `02-openstack-endpoints.png` |
| 3 | Projets / utilisateurs Keystone | `openstack project list` et `openstack user list` | `03-keystone.png` |
| 4 | Conteneurs Swift | `openstack container list` | `04-swift-containers.png` |
| 5 | Objets photos de séance | `openstack object list attendance-photos` | `05-swift-session-photos.png` |
| 6 | Objets références | `openstack object list student-references` | `06-swift-references.png` |
| 7 | Image Glance | `openstack image list` | `07-glance-image.png` |
| 8 | Stack Heat | `openstack stack show attendance-stack` | `08-heat-stack.png` |
| 9 | VMs Nova | `openstack server list` | `09-nova-servers.png` |
| 10 | Réseau Neutron | `openstack network list` / `openstack subnet list` | `10-neutron.png` |
| 11 | Nœuds k3s | `kubectl get nodes -o wide` | `11-k3s-nodes.png` |

---

## B. Kubernetes — Personne 2

| # | Capture | Commande | Fichier |
|---|---|---|---|
| 12 | Pods | `kubectl -n attendance get pods -o wide` | `12-k8s-pods.png` |
| 13 | Services | `kubectl -n attendance get svc` | `13-k8s-services.png` |
| 14 | HPA | `kubectl -n attendance get hpa` | `14-k8s-hpa.png` |
| 15 | Ingress | `kubectl -n attendance get ingress` | `15-k8s-ingress.png` |
| 16 | Images GHCR | Page GitHub Packages | `16-ghcr-packages.png` |
| 17 | Logs reconnaissance | `kubectl -n attendance logs -l app=face-recognition-service --tail=80` | `17-face-logs.png` |
| 18 | Logs attente des événements | `kubectl -n attendance logs -l app=attendance-service --tail=80` | `18-attendance-logs.png` |

---

## C. Application / démo — Personne 3

| # | Capture | Description | Fichier |
|---|---|---|---|
| 19 | Login | Interface de connexion | `19-login.png` |
| 20 | Module | Module `CLOUD101` créé | `20-module.png` |
| 21 | Étudiants | Liste des étudiants S001-S005 | `21-students.png` |
| 22 | Photos référence | Upload des photos de référence | `22-reference-photos.png` |
| 23 | Liste officielle | Import CSV réussi | `23-official-list.png` |
| 24 | Photo de groupe | Upload de la photo de séance | `24-group-photo.png` |
| 25 | Session PROCESSING | Statut en cours | `25-session-processing.png` |
| 26 | Session COMPLETED | Session terminée | `26-session-completed.png` |
| 27 | Tableau P/A | Liste finale des présences | `27-attendance-table.png` |
| 28 | CSV exporté | Contenu du fichier CSV | `28-exported-csv.png` |

---

## D. Base de données — Personne 3

| # | Capture | Commande SQL | Fichier |
|---|---|---|---|
| 29 | Sessions | `SELECT * FROM attendance_sessions;` | `29-sessions.png` |
| 30 | Présences | `SELECT student_id, status, confidence FROM attendance_records;` | `30-records.png` |
| 31 | Résultats reconnaissance | `SELECT * FROM recognition_results;` | `31-recognition-results.png` |
| 32 | Métadonnées Swift (preuve pas d'image en DB) | `SELECT * FROM photo_objects;` | `32-photo-metadata.png` |

Commande psql :

```bash
docker compose exec postgres psql -U attendance -d attendance
# ou en K8s :
kubectl -n attendance exec -it deploy/postgres -- psql -U attendance -d attendance
```

---

## E. Vidéo de démonstration (optionnel mais recommandé)

Durée : 2 à 4 minutes.

Ordre recommandé :

1. Connexion.
2. Présentation du module et des étudiants.
3. Upload des photos de référence.
4. Import de la liste officielle.
5. Upload de la photo de groupe.
6. Attente du statut `COMPLETED`.
7. Tableau P/A.
8. Export CSV.
9. Montrer rapidement Swift (`openstack object list attendance-photos`) et PostgreSQL.

Fichier : `docs/screenshots/demo-video.mp4` (ou lien vers un drive).

---

## Vérification finale des preuves

- [ ] Toutes les captures sont lisibles.
- [ ] Les noms de fichiers suivent le format `NN-description.png`.
- [ ] Aucun secret (mot de passe, token) n'apparaît dans les captures.
- [ ] Les captures sont insérées dans le rapport final.
- [ ] La vidéo, si elle existe, est accessible.
