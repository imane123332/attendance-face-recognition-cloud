# Déroulé de la vidéo (10 minutes)

Objectif : montrer le flux complet **photo → Swift → reconnaissance → P/A** sur DevStack, puis les
concepts cloud. Enregistrer l'écran en 1080p, avec une voix off. Chaque membre présente une partie.

| Temps | Partie | Ce qu'on montre à l'écran | Qui |
|---|---|---|---|
| 0:00 – 0:45 | Introduction | Titre, membres du groupe, problème (prise de présence manuelle) et objectif | [Nom 1] |
| 0:45 – 2:00 | Architecture | `docs/images/architecture.png`, en suivant les flèches 1 à 8 | [Nom 1] |
| 2:00 – 3:30 | Infrastructure OpenStack | Horizon ou terminal : `openstack service list`, `openstack stack show attendance-stack`, `openstack server list` (4 VM), `openstack container list`, `infra/terraform/swift.tf` | [Nom 2] |
| 3:30 – 4:30 | Kubernetes | `kubectl get nodes`, `kubectl -n attendance get pods,svc,hpa` | [Nom 2] |
| 4:30 – 7:00 | **Démo du flux complet** | 1. Connexion enseignant. 2. Créer la séance et importer la liste officielle. 3. Envoyer la photo du groupe. 4. `openstack object list attendance-photos` (la photo est dans Swift). 5. Feuille P/A : S001 P, S002 P, S003 A. 6. Correction manuelle d'un statut. 7. Export CSV. 8. E-mail reçu dans MailHog | [Nom 3] |
| 7:00 – 8:00 | Sécurité et RGPD | Connexion admin, carte « 9) RGPD » : retrait du consentement, export JSON, effacement ; `openstack object show` avec `X-Delete-At` | [Nom 4] |
| 8:00 – 9:15 | Observabilité et élasticité | Grafana (séances, latence), une trace Jaeger, une alerte reçue ; montée en charge : `kubectl get hpa -w` pendant l'envoi de plusieurs photos | [Nom 4] |
| 9:15 – 9:45 | CI/CD | Onglet *Actions* de GitHub : lint → tests → e2e → images | [Nom 5] |
| 9:45 – 10:00 | Conclusion | Limites et améliorations, remerciements | [Nom 5] |

## Avant d'enregistrer

- Lancer `infra/devstack/scripts/06-collect-evidence.sh` pour avoir les sorties prêtes.
- Préparer une photo de groupe où certains inscrits sont absents (pour voir des A).
- Comptes de démo : `teacher@demo.local` / `teacher123`, `admin@demo.local` / `admin123`.
- Masquer les mots de passe, jetons et IP publiques à l'écran.
- Si une étape est lente en direct (reconnaissance au premier appel), couper au montage.
