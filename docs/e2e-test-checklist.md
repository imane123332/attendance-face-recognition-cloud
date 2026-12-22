# Checklist de test end-to-end — Démonstration

Objectif : valider le flux complet :

```text
photo -> Swift -> Kafka -> reconnaissance faciale -> PostgreSQL -> liste P/A -> export CSV
```

Coche chaque étape pendant le test. Note l'heure et l'ID de session pour retrouver les traces.

---

## 0. Avant de commencer

- [ ] Application accessible : `http://localhost:3000` (local) ou URL Ingress/NodePort (DevStack).
- [ ] Comptes de démo disponibles :
  - `teacher@demo.local` / `teacher123`
  - `admin@demo.local` / `admin123`
- [ ] Données de démo prêtes dans `demo-data/` :
  - [ ] `official_list.csv`
  - [ ] 3 à 5 photos de référence (consentement ou images synthétiques)
  - [ ] 1 photo de groupe avec certains étudiants présents
- [ ] Swift accessible et conteneurs présents :
  - [ ] `student-references`
  - [ ] `attendance-photos`

---

## 1. Connexion

- [ ] Ouvrir le frontend.
- [ ] Se connecter avec `teacher@demo.local` / `teacher123`.
- [ ] Vérifier que le nom du professeur s'affiche.

Preuve : capture `01-login.png`

---

## 2. Préparer le référentiel

### 2.1 Module

- [ ] Créer le module `CLOUD101` — *Architecture des services cloud*.
- [ ] Récupérer le `Module ID` (UUID).

### 2.2 Étudiants

Pour chaque étudiant de la liste officielle :

- [ ] `S001` créé avec prénom/nom/email.
- [ ] `S002` créé avec prénom/nom/email.
- [ ] `S003` créé avec prénom/nom/email.
- [ ] `S004` créé avec prénom/nom/email.
- [ ] `S005` créé avec prénom/nom/email.
- [ ] Consentement biométrique coché pour les étudiants photographiés.

### 2.3 Inscriptions

- [ ] Chaque étudiant inscrit au module `CLOUD101` pour `2025-2026`.

### 2.4 Photos de référence

- [ ] Uploader la photo de référence de `S001`.
- [ ] Uploader la photo de référence de `S002`.
- [ ] Uploader la photo de référence de `S003`.
- [ ] Uploader la photo de référence de `S004` ou `S005` si disponible.

Vérification Swift :

```bash
openstack object list student-references
```

ou en local :

```bash
docker compose exec attendance-app ls -R /app/data/storage
```

- [ ] Les objets apparaissent bien dans `student-references`.
- [ ] PostgreSQL contient les métadonnées et **pas les images** :

```sql
SELECT student_id, container, object_key, checksum, size_bytes
FROM reference_photos;
```

Preuve : capture `02-reference-photos.png`

---

## 3. Importer la liste officielle

- [ ] Dans l'UI, sélectionner le module `CLOUD101`.
- [ ] Date de séance : `2026-12-20`.
- [ ] Importer `demo-data/official_list.csv`.
- [ ] Vérifier en base :

```sql
SELECT * FROM official_lists;
SELECT * FROM official_list_items;
```

- [ ] Les 5 matricules `S001` à `S005` sont présents.

Preuve : capture `03-official-list.png`

---

## 4. Prendre la présence

- [ ] Cliquer sur **Prendre présence**.
- [ ] Sélectionner le module `CLOUD101`, la date et la liste officielle.
- [ ] Choisir la photo de groupe (`demo-data/photos/group.jpg`).
- [ ] Cliquer sur **Envoyer photo & lancer reconnaissance**.
- [ ] Noter le `Session ID` : `................`

### Vérifications techniques pendant le traitement

- [ ] La session passe en `PROCESSING` puis `COMPLETED` :

```sql
SELECT id, status, created_at FROM attendance_sessions ORDER BY created_at DESC LIMIT 1;
```

- [ ] La photo est dans Swift :

```bash
openstack object list attendance-photos
```

- [ ] Les événements Kafka circulent :

```bash
docker compose logs -f face-recognition-service | Select-String "attendance.photo.uploaded"
docker compose logs -f attendance-service | Select-String "attendance.face.recognized"
docker compose logs -f notification-service | Select-String "attendance.sheet.generated"
```

En DevStack / k3s :

```bash
kubectl -n attendance logs -l app=face-recognition-service --tail=100
kubectl -n attendance logs -l app=attendance-service --tail=100
kubectl -n attendance logs -l app=notification-service --tail=100
```

- [ ] Les résultats de reconnaissance sont enregistrés :

```sql
SELECT * FROM recognition_results ORDER BY created_at DESC LIMIT 20;
```

Preuves : captures `04-upload-group-photo.png`, `05-kafka-logs.png`, `06-swift-objects.png`

---

## 5. Vérifier la liste P/A

- [ ] Entrer le `Session ID` dans l'UI.
- [ ] Cliquer sur **Voir session** : statut `COMPLETED`.
- [ ] Cliquer sur **Voir présences**.
- [ ] Le tableau affiche matricule, nom, prénom, statut **P/A**, confiance.
- [ ] Au moins un étudiant est `P`.
- [ ] Au moins un étudiant est `A` (celui absent de la photo de groupe).

Vérification SQL :

```sql
SELECT s.student_number, s.first_name, s.last_name, ar.status, ar.confidence
FROM attendance_records ar
JOIN students s ON s.id = ar.student_id
WHERE ar.session_id = '<SESSION_ID>'
ORDER BY s.student_number;
```

Preuve : capture `07-attendance-table.png`

---

## 6. Exporter le CSV

- [ ] Cliquer sur **Exporter CSV (P/A)**.
- [ ] Le fichier téléchargé contient l'en-tête :

```csv
student_number,first_name,last_name,status,confidence
```

- [ ] Les statuts sont bien `P` et `A`.
- [ ] Enregistrer le fichier dans `demo-data/attendance_export.csv` (local).

Preuve : capture `08-exported-csv.png`

---

## 7. Checklist finale

- [ ] Le flux complet est validé de bout en bout.
- [ ] Aucune photo binaire n'est stockée dans PostgreSQL.
- [ ] Les objets Swift existent dans les 2 conteneurs.
- [ ] Les 3 topics Kafka ont été observés dans les logs.
- [ ] La liste P/A est correcte.
- [ ] Le CSV est exporté.
- [ ] Toutes les captures sont nommées et classées dans `docs/screenshots/`.
- [ ] Les bugs éventuels sont notés dans `docs/bugs-found.md`.

---

## Résultat du test

| Champ | Valeur |
|---|---|
| Date du test | |
| Environnement | Local / DevStack |
| Session ID | |
| Étudiants présents (P) | |
| Étudiants absents (A) | |
| Test réussi | OUI / NON |
| Remarques | |
