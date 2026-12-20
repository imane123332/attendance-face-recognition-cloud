# Données de démonstration

Ce dossier contient les données utilisées pour la démo.

## Contenu

```text
demo-data/
  official_list.csv       # liste officielle (versionnée, sans donnée biométrique)
  photos/                 # photos de référence et photo de groupe (NON versionnées)
  attendance_export.csv   # CSV exporté pendant la démo (à ajouter après le test)
```

## Liste officielle

`official_list.csv` contient 5 étudiants :

```csv
student_number
S001
S002
S003
S004
S005
```

## Photos

Mettre les photos dans `demo-data/photos/` :

- `S001.jpg`, `S002.jpg`, `S003.jpg`, `S004.jpg`, `S005.jpg` — portraits de référence
- `group.jpg` — photo de groupe avec une partie des étudiants

**Important :**

- Ce dossier est ignoré par Git (`.gitignore`). Les photos ne doivent pas être pushées.
- Utiliser des images de démo, synthétiques ou obtenues avec consentement explicite.
- Ne jamais publier de vraies photos d'étudiants sans autorisation.

## Après la démo

Copier le CSV exporté depuis le navigateur vers :

```text
demo-data/attendance_export.csv
```

Ce fichier peut être versionné s'il ne contient que des matricules, noms et statuts P/A.
