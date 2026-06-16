#!/usr/bin/env bash
set -euo pipefail

REMOTE_USER="yauheni"
REMOTE_HOST="userver.local"
REMOTE_DIR="cv-creator"
IMAGE="yauheniparakhnevich/yp-repo:cv-creator-web"
SSH_TARGET="${REMOTE_USER}@${REMOTE_HOST}"

echo "=== CV Creator Build & Deploy ==="

# Build for linux/amd64 (production server architecture)
echo "Building image for linux/amd64..."
docker build --platform linux/amd64 -t "$IMAGE" .

# Push to Docker Hub registry
echo "Pushing to Docker Hub..."
docker push "$IMAGE"

# Use a single SSH control socket to avoid repeated password prompts
SSH_SOCK="/tmp/deploy-cv-creator-$$"
ssh -fNM -S "$SSH_SOCK" "$SSH_TARGET"
trap 'ssh -S "$SSH_SOCK" -O exit "$SSH_TARGET" 2>/dev/null' EXIT

ssh_cmd() { ssh -S "$SSH_SOCK" "$SSH_TARGET" "$@"; }
scp_cmd() { scp -o "ControlPath=$SSH_SOCK" "$@"; }

# Copy compose file and .env
echo "Syncing compose file and .env..."
ssh_cmd "mkdir -p ~/${REMOTE_DIR}"
scp_cmd docker-compose.prod.yml "${SSH_TARGET}:~/${REMOTE_DIR}/docker-compose.yml"
scp_cmd .env "${SSH_TARGET}:~/${REMOTE_DIR}/.env"

# Pull latest image and restart on remote
echo "Pulling and starting services on ${REMOTE_HOST}..."
ssh_cmd "cd ~/${REMOTE_DIR} && docker compose pull && docker compose down --remove-orphans && docker compose up -d --remove-orphans"

echo ""
echo "Deployed! Service available at http://${REMOTE_HOST}:8952"
