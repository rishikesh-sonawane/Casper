#!/usr/bin/env bash
# Start/stop the local SearXNG that research/search.py uses as its primary
# search backend (last-plan.md P4).
#
#   ./scripts/searxng.sh start    # up, wait until JSON answers
#   ./scripts/searxng.sh stop     # down
#   ./scripts/searxng.sh status   # exit 0 when healthy, 1 otherwise
#   ./scripts/searxng.sh logs     # follow container logs
#
# The container is bound to 127.0.0.1 and is meant to be stopped when research
# goes idle: `make budget` counts it as a heavy process. Run `make budget` as its
# own command — a shell line that mentions searxng (`./scripts/searxng.sh stop
# && make budget`) is itself seen by the process scan as a resident searxng.
set -euo pipefail

COMPOSE_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/../docker/searxng" && pwd)"
PORT="${SEARXNG_PORT:-8081}"
READY_TIMEOUT_S="${SEARXNG_READY_TIMEOUT_S:-60}"

compose() {
  docker compose --project-directory "${COMPOSE_DIR}" -f "${COMPOSE_DIR}/docker-compose.yml" "$@"
}

healthy() {
  curl -fsS --max-time 3 "http://127.0.0.1:${PORT}/healthz" >/dev/null 2>&1
}

wait_ready() {
  local waited=0
  while (( waited < READY_TIMEOUT_S )); do
    if healthy; then
      return 0
    fi
    sleep 1
    waited=$(( waited + 1 ))
  done
  return 1
}

case "${1:-status}" in
  start)
    if healthy; then
      echo "searxng: already up on 127.0.0.1:${PORT}"
      exit 0
    fi
    compose up -d
    if wait_ready; then
      echo "searxng: ready on 127.0.0.1:${PORT}"
    else
      echo "searxng: not ready after ${READY_TIMEOUT_S}s (see: $0 logs)" >&2
      exit 1
    fi
    ;;
  stop)
    compose down --remove-orphans >/dev/null
    echo "searxng: stopped"
    ;;
  status)
    if healthy; then
      echo "searxng: up on 127.0.0.1:${PORT}"
    else
      echo "searxng: down"
      exit 1
    fi
    ;;
  logs)
    compose logs -f --tail 50
    ;;
  *)
    echo "usage: $0 {start|stop|status|logs}" >&2
    exit 2
    ;;
esac
