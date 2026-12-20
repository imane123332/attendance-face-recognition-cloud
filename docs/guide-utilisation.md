# Guide d'utilisation — Démonstration du flux complet

## 1. Connexion
- Ouvrir le frontend : `http://localhost:3000` (local) ou l'URL Ingress/NodePort (DevStack).
- Se connecter avec un compte enseignant/admin.
  - Démo local : `teacher@demo.local` / `teacher123` (ou `admin@demo.local` / `admin123`).

## 2. Préparer le référentiel

### 2.1 Créer un module
- Menu "Créer / voir modules" : renseigner code et nom.
- Exemple : `CLOUD101` — *Architecture des services cloud*.

### 2.2 Ajouter les étudiants
Pour chaque étudiant :
- Matricule (ex: `S001`), nom/prénom, email.
- Cocher **Consentement biométrique (RGPD)** si accord obtenu.
- Enregistrer.

### 2.3 Inscrire les étudiants au module
- Renseigner `Student ID` et `Module ID` (UUIDs retournés par l'API).
- Renseigner l'année académique (ex: `2025-2026`).

### 2.4 Uploader les photos de référence (stockage Swift)
Pour chaque étudiant :
- sélectionner l'étudiant (UUID) ;
- choisir une photo de visage (portrait) ;
- cliquer "Uploader vers Swift".

**Ce qui se passe :**
- le fichier est envoyé au `student-service` ;
- le binaire est stocké dans Swift (conteneur `student-references`), avec une date d'expiration (`X-Delete-After`, champ `delete_after_seconds` de la réponse) ;
- PostgreSQL stocke uniquement les métadonnées (container, object key, checksum, taille).

## 3. Importer la liste officielle (administration)

- Préparer un CSV avec une colonne `student_number` :

```csv
student_number
S001
S002
S003
```

- Dans l'UI : renseigner `Module ID`, date de séance, libellé, puis importer le fichier.
- L'API crée une `official_list` et ses `official_list_items` en PostgreSQL.

## 4. Prendre la présence (flux complet)

1. L'enseignant prend une photo du groupe d'étudiants présents.
2. Dans l'UI "Prendre présence" : sélectionner module, date, (optionnel) liste officielle, puis choisir la photo.
3. Cliquer **Envoyer photo & lancer reconnaissance**.

### Flux technique déclenché

1. **Frontend -> attendance-service** : POST multipart `/sessions`.
2. **attendance-service -> Swift** : upload de la photo dans `attendance-photos` (objet binaire).
3. **attendance-service -> PostgreSQL** : création `attendance_sessions` (status=PROCESSING) + `photo_objects` (métadonnées Swift).
4. **attendance-service -> Kafka** : publication `attendance.photo.uploaded`.
5. **face-recognition-service** (consumer Kafka) :
   - télécharge la photo depuis Swift ;
   - détecte les visages ;
   - calcule les embeddings (modèles Hugging Face `opencv/face_detection_yunet` + `opencv/face_recognition_sface`) ;
   - charge les photos/embeddings de référence des étudiants du module (Swift + PostgreSQL) ;
   - matche les visages (distance cosinus / seuil configurable) ;
   - publie `attendance.face.recognized`.
6. **attendance-service** (consumer Kafka) :
   - lit la liste officielle (ou les inscrits du module) depuis PostgreSQL ;
   - compare les IDs reconnus vs roster officiel ;
   - écrit `attendance_records` avec `P` (présent) ou `A` (absent) ;
   - met la session en `COMPLETED` ;
   - publie `attendance.sheet.generated`.
7. **notification-service** : consomme `attendance.sheet.generated` et notifie (log + SMTP MailHog en démo).

## 5. Consulter et exporter

- Entrer le `Session ID`.
- Cliquer **Voir session** (statut) puis **Voir présences**.
- La table affiche : matricule, nom, prénom, statut **P/A**, confiance.
- Cliquer **Exporter CSV (P/A)** pour télécharger le fichier.

Exemple CSV exporté :
```csv
student_number,first_name,last_name,status,confidence
S001,Sara,Amrani,P,0.9821
S002,Youssef,El Idrissi,A,
S003,Imane,Bennani,P,0.9510
```

## 6. Vérifications utiles (local)

```bash
# services
docker compose ps

# logs face recognition
docker compose logs -f face-recognition-service

# logs attendance consumer
docker compose logs -f attendance-service

# Kafka topics
docker compose exec kafka kafka-topics --bootstrap-server localhost:9092 --list

# PostgreSQL
docker compose exec postgres psql -U attendance -d attendance -c "SELECT * FROM attendance_sessions;"
docker compose exec postgres psql -U attendance -d attendance -c "SELECT student_id, status, confidence FROM attendance_records;"

# objets stockés (mode local)
ls -R ./data/storage  # (dans le volume docker)
```

## 7. Cas RGPD / données biométriques

- Ne charger que des photos d'étudiants ayant donné leur **consentement**.
- Les photos sont stockées dans Swift (conteneur privé), pas en DB.
- Les embeddings sont des données biométriques dérivées : accès restreint, finalité présence.
- L'application refuse une photo de référence sans consentement (HTTP 409).
- Carte **8** : corriger un statut P/A à la main (source `MANUAL`, action journalisée).
- Carte **9** (compte admin) : export des données (droit d'accès), retrait du consentement,
  suppression de l'étudiant (droit à l'effacement : objets Swift + base), purge des photos de séance.
- Les photos sont supprimées automatiquement à la fin de leur durée de rétention (définie dans Terraform : 90 jours pour les photos de séance, 365 pour les références ; 30 jours / jamais en stockage local). Swift les supprime aussi lui-même grâce à `X-Delete-After`.
- Détails, matrice des rôles et correspondance avec Keystone : [securite-rgpd.md](securite-rgpd.md).

## 8. Dépannage

- **Session reste PROCESSING** : vérifier Kafka, logs `face-recognition-service` et `attendance-service`.
- **Aucun visage détecté** : photo floue / mauvaise luminosité ; vérifier `FACE_DETECTOR_BACKEND` et modèle.
- **Mauvais matching** : ajuster `FACE_DISTANCE_THRESHOLD`, améliorer photos de référence.
- **Erreur Swift** : vérifier `STORAGE_BACKEND`, credentials Keystone, conteneurs.
- **Erreur DB** : vérifier `DATABASE_URL`, que le schéma `sql/001_schema.sql` est appliqué.
