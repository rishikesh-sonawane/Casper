#!/usr/bin/env bash
# Liveness probe for the backend container.
set -euo pipefail

# python, not curl: the slim image has no curl.
python -c "import urllib.request; urllib.request.urlopen('http://localhost:${BACKEND_PORT:-8000}/health', timeout=4)"
