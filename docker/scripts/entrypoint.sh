#!/usr/bin/env bash
# Container startup script for the Casper backend.
set -euo pipefail

echo "[casper] running migrations/init (placeholder)"
mkdir -p data/sqlite data/chroma_db sandbox/logs

echo "[casper] starting backend"
exec uvicorn src.l1_frontend.webui_server:create_app --host 0.0.0.0 --port "${BACKEND_PORT:-8000}" --factory