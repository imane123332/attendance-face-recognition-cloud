#!/bin/sh
# Generates config.js at container start from environment variables, so the same
# image works with docker-compose (localhost ports) and Kubernetes (Ingress paths).
set -e
cat > /usr/share/nginx/html/config.js <<JS
window.AUTH_API_URL = "${AUTH_API_URL:-http://localhost:8001}";
window.STUDENT_API_URL = "${STUDENT_API_URL:-http://localhost:8002}";
window.ATTENDANCE_API_URL = "${ATTENDANCE_API_URL:-http://localhost:8004}";
JS
echo "config.js generated: AUTH=${AUTH_API_URL:-default} STUDENT=${STUDENT_API_URL:-default} ATT=${ATTENDANCE_API_URL:-default}"
