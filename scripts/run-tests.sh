#!/usr/bin/env bash
# Lance les tests de chaque microservice dans un processus pytest separe
# (chaque service a son propre paquet "app").
#
#   scripts/run-tests.sh                      # tous les services
#   scripts/run-tests.sh student-service      # un seul
#
# Les tests d'integration utilisent PostgreSQL (TEST_DATABASE_URL, par defaut
# localhost:5432/attendance_test) ; ils sont ignores si la base ne repond pas :
#   docker run -d --name pg-test -p 5432:5432 -e POSTGRES_USER=attendance \
#     -e POSTGRES_PASSWORD=attendance_pwd -e POSTGRES_DB=attendance_test postgres:16
set -euo pipefail
cd "$(dirname "$0")/.."
services=("$@")
[ ${#services[@]} -eq 0 ] && services=(auth-service student-service attendance-service face-recognition-service notification-service)
status=0
for s in "${services[@]}"; do
  echo "=== $s"
  python -m pytest -q -p no:cacheprovider "tests/$s" || status=1
done
exit $status
