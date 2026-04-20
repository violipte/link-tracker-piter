#!/bin/bash
# deploy.sh - Deploy example for Docker Swarm
# Usage: bash deploy.sh
#
# Set these variables via environment or edit below:
#   SERVER=root@your.server.ip
#   REMOTE_DIR=/opt/link-tracker

SERVER="${SERVER:-root@YOUR_SERVER_IP}"
REMOTE_DIR="${REMOTE_DIR:-/opt/link-tracker}"
LOCAL_DIR="$(cd "$(dirname "$0")" && pwd)"

echo "=== Deploy Link Tracker ==="
echo "Local:  $LOCAL_DIR"
echo "Server: $SERVER:$REMOTE_DIR"
echo ""

if [[ "$SERVER" == *"YOUR_SERVER_IP"* ]]; then
    echo "ERROR: edit this script or set SERVER env var before running."
    exit 1
fi

echo "[1/4] Sending files..."
scp -r \
    "$LOCAL_DIR/app.py" \
    "$LOCAL_DIR/database.py" \
    "$LOCAL_DIR/hotmart.py" \
    "$LOCAL_DIR/youtube.py" \
    "$LOCAL_DIR/insights.py" \
    "$LOCAL_DIR/requirements.txt" \
    "$LOCAL_DIR/Dockerfile" \
    "$LOCAL_DIR/docker-compose.yml" \
    "$LOCAL_DIR/static" \
    "$LOCAL_DIR/frontend_dist" \
    "$SERVER:$REMOTE_DIR/" || { echo "Failed to send files"; exit 1; }

echo "[2/4] Rebuilding Docker image..."
ssh "$SERVER" "cd $REMOTE_DIR && docker build -t link-tracker-link-tracker . 2>&1 | tail -5"

echo "[3/4] Updating service..."
ssh "$SERVER" "docker service update --force link-tracker 2>&1 | tail -3"

echo "[4/4] Verifying..."
sleep 5
ssh "$SERVER" "docker service ps link-tracker --format '{{.CurrentState}}' | head -1"

echo ""
echo "=== Deploy complete ==="
