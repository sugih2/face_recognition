#!/bin/bash

set -e

PROJECT_DIR="/opt/face-recognition"
COMPOSE_FILE="docker-compose.prod.yml"
SERVICE_NAME="face-service"
HOST_PORT="8012"

echo "=========================================="
echo " Deploy Face Recognition Service"
echo " $(date '+%Y-%m-%d %H:%M:%S')"
echo "=========================================="

cd $PROJECT_DIR
echo "[1/6] Working directory: $(pwd)"

echo "[2/6] Pulling latest code..."
git reset --hard HEAD
git pull origin main
echo "✓ Code updated"

echo "[3/6] Hapus container lama..."
docker compose -f $COMPOSE_FILE rm -f $SERVICE_NAME 2>/dev/null || true
docker image prune -f --filter "label=service=face-recognition" 2>/dev/null || true
echo "✓ Container lama dibersihkan"

echo "[4/6] Rebuilding Docker image..."
docker compose -f $COMPOSE_FILE build $SERVICE_NAME
echo "✓ Image rebuilt"

echo "[5/6] Restarting service..."
docker compose -f $COMPOSE_FILE up -d --force-recreate $SERVICE_NAME
echo "✓ Service restarted"

echo "[6/6] Waiting for service to be healthy..."
MAX_WAIT=180
WAITED=0
HEALTHY=false

while [ $WAITED -lt $MAX_WAIT ]; do
    STATUS=$(curl -s -o /dev/null -w "%{http_code}" \
        --connect-timeout 5 \
        --max-time 10 \
        http://127.0.0.1:${HOST_PORT}/health 2>/dev/null || echo "000")

    echo "  Status: $STATUS | ($WAITED/$MAX_WAIT detik)"

    if [ "$STATUS" = "200" ]; then
        HEALTHY=true
        echo "✓ Service healthy!"
        break
    fi

    sleep 10
    WAITED=$((WAITED + 10))
done

if [ "$HEALTHY" != "true" ]; then
    echo "✗ Service tidak respond setelah ${MAX_WAIT} detik!"
    docker compose -f $COMPOSE_FILE logs --tail=50 $SERVICE_NAME
    exit 1
fi

docker image prune -f
echo "✓ Dangling image dibersihkan"

echo ""
echo "=========================================="
echo " Deploy selesai! $(date '+%Y-%m-%d %H:%M:%S')"
echo "=========================================="
docker compose -f $COMPOSE_FILE ps $SERVICE_NAME