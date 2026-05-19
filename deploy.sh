#!/bin/bash

set -e

PROJECT_DIR="/opt/face-recognition"
COMPOSE_FILE="docker-compose.prod.yml"
SERVICE_NAME="face-service"

echo "=========================================="
echo " Deploy Face Recognition Service"
echo " $(date '+%Y-%m-%d %H:%M:%S')"
echo "=========================================="

cd $PROJECT_DIR
echo "[1/5] Working directory: $(pwd)"

echo "[2/5] Pulling latest code..."
git reset --hard HEAD
git pull origin main
echo "✓ Code updated"

echo "[3/5] Rebuilding Docker image..."
sudo docker compose -f $COMPOSE_FILE build --no-cache $SERVICE_NAME
echo "✓ Image rebuilt"

echo "[4/5] Restarting service..."
sudo docker compose -f $COMPOSE_FILE up -d --force-recreate $SERVICE_NAME
echo "✓ Service restarted"

echo "[5/5] Waiting for service to be healthy..."
MAX_WAIT=120
WAITED=0

while [ $WAITED -lt $MAX_WAIT ]; do
    STATUS=$(curl -s -o /dev/null -w "%{http_code}" http://127.0.0.1:8001/health 2>/dev/null)
    if [ "$STATUS" = "200" ]; then
        echo "✓ Service healthy!"
        break
    fi
    echo "  Menunggu... ($WAITED/$MAX_WAIT detik)"
    sleep 5
    WAITED=$((WAITED + 5))
done

if [ $WAITED -ge $MAX_WAIT ]; then
    echo "✗ Service tidak respond!"
    sudo docker compose -f $COMPOSE_FILE logs --tail 30 $SERVICE_NAME
    exit 1
fi

echo ""
echo "=========================================="
echo " Deploy selesai! $(date '+%Y-%m-%d %H:%M:%S')"
echo "=========================================="
sudo docker compose -f $COMPOSE_FILE ps $SERVICE_NAME
