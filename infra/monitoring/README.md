# Observabilité : logs, métriques, traces, alertes

| Pilier | Outil | Ce qui est collecté |
|---|---|---|
| **Métriques** | Prometheus (`/metrics` de chaque service) | trafic et latence HTTP, séances créées, feuilles P/A, présents/absents, durée photo → P/A, temps de reconnaissance, visages reconnus/non reconnus, messages Kafka (ok/erreur), connexions, notifications |
| **Logs centralisés** | Grafana Alloy → Loki | logs JSON des microservices avec `service`, `level`, `session_id`, `trace_id` ; rétention 7 jours |
| **Traces** | OpenTelemetry → Jaeger | une trace par photo, de `POST /sessions` à la notification, à travers les 3 topics Kafka (contexte W3C dans le champ `_trace` des messages) |
| **Alertes** | Prometheus + Alertmanager | microservice injoignable, erreurs 5xx > 5 %, modèles non chargés, erreurs Kafka, séance en échec, reconnaissance lente (p95 > 30 s) |
| **Tableau de bord** | Grafana | `Gestion d'absence - vue d'ensemble` (provisionné automatiquement) |

## En local (docker-compose)

```bash
docker compose -f docker-compose.yml -f docker-compose.monitoring.yml up -d
```

| Outil | URL |
|---|---|
| Grafana | http://localhost:3001 (admin / admin) |
| Prometheus | http://localhost:9090 (Status → Targets, Alerts) |
| Alertmanager | http://localhost:9093 |
| Jaeger | http://localhost:16686 |
| MailHog (e-mails d'alerte et de notification) | http://localhost:8025 |

### Démonstration
1. Faire une prise de présence (frontend ou `scripts/demo_flow.ps1`) : les tuiles du tableau
   de bord comptent la séance, les présents et les absents.
2. **Logs** : dans le panneau Loki, coller le `session_id` de la séance dans le filtre
   « Séance » : on voit le parcours dans les 4 services.
3. **Traces** : cliquer sur un `trace_id`, ou ouvrir Jaeger → service `attendance-service` :
   environ 8 spans sur 3 services (envoi, téléchargement Swift, détection, matching, consommateurs Kafka).
4. **Alerte** : `docker compose stop notification-service`. Au bout d'environ 1 min,
   `MicroserviceDown` passe en *firing* et un e-mail arrive dans MailHog. `docker compose start notification-service`
   envoie ensuite l'e-mail de résolution.

## Sur Kubernetes (k3s)

```bash
helm repo add prometheus-community https://prometheus-community.github.io/helm-charts
helm repo add grafana https://grafana.github.io/helm-charts
helm repo update
kubectl create namespace monitoring
helm install monitoring prometheus-community/kube-prometheus-stack -n monitoring -f infra/monitoring/k8s/values-kube-prometheus-stack.yaml
helm install loki grafana/loki -n monitoring -f infra/monitoring/k8s/values-loki.yaml
helm install alloy grafana/alloy -n monitoring -f infra/monitoring/k8s/values-alloy.yaml
kubectl apply -f infra/monitoring/k8s/jaeger.yaml
kubectl apply -f infra/monitoring/k8s/podmonitor.yaml -f infra/monitoring/k8s/prometheus-rules.yaml -f infra/monitoring/k8s/grafana-dashboard-configmap.yaml
```

Pour activer les traces, ajouter au ConfigMap applicatif (`infra/k8s/configmap.yaml`, Person 2) :
`OTEL_EXPORTER_OTLP_ENDPOINT: http://jaeger.monitoring.svc.cluster.local:4318`.

Grafana : `http://<IP d'un nœud>:30300`.

## Fichiers

| Fichier | Rôle |
|---|---|
| `prometheus/prometheus.yml`, `prometheus/alerts.yml` | collecte et règles d'alerte (docker-compose) |
| `alertmanager/alertmanager.yml` | envoi des alertes par e-mail (MailHog en démo) |
| `loki/loki.yml`, `alloy/config.alloy` | stockage et collecte des logs |
| `grafana/` | sources de données et tableau de bord provisionnés |
| `k8s/` | équivalents Kubernetes (PodMonitor, PrometheusRule, valeurs Helm, Jaeger, ConfigMap du tableau de bord) |

Le code commun aux services est dans `services/*/app/observability.py` (fichier identique
dans chaque service).
