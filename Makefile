# Casper — single Makefile. Everything runs on .venv-tts (Python 3.12)
# because Kokoro TTS requires Python <3.13. That venv is now the main runtime.

.PHONY: help setup install dev test frontend frontend-test smoke quality run stop lint format clean docker-up demo-stt demo-tts live-stt menubar budget budget-baseline

help:
	@echo "Casper Makefile"
	@echo "  setup        Create .venv-tts (py3.12) + install all deps"
	@echo "  install      Install production dependencies"
	@echo "  dev          Install development dependencies"
	@echo "  test         Run pytest suite with coverage"
	@echo "  frontend     Build the React frontend (frontend/dist)"
	@echo "  menubar      Build the Mac menu bar app (build/Casper.app)"
	@echo "  frontend-test  Vitest component tests + Playwright E2E (system Chrome)"
	@echo "  smoke        Feed fixture WAV through /ws; assert transcript, audio + latency"
	@echo "  quality      Score Casper on 48 questions and voice clips (~9 min, ~48 model requests)"
	@echo "  run          Start the Casper daemon (src/main.py)"
	@echo "  stop         Gracefully stop the running Casper daemon (SIGTERM)"
	@echo "  demo-stt     Record your voice and transcribe it (real STT)"
	@echo "  demo-tts     Hear Casper speak (real TTS)"
	@echo "  live-stt     Talk to the RUNNING daemon — it hears you via /ws"
	@echo "  budget       Check device RSS/disk/process ceilings (last-plan.md §4)"
	@echo "  budget-baseline  Record the current state as the budget baseline"
	@echo "  lint         Run ruff + mypy"
	@echo "  format       Run black + isort"
	@echo "  clean        Remove caches and build artifacts"
	@echo "  docker-up    Start multi-container deployment (docker compose)"

setup:
	@echo "Using /opt/homebrew/bin/python3.12 (Kokoro requires Python <3.13)"
	/opt/homebrew/bin/python3.12 -m venv .venv-tts
	.venv-tts/bin/pip install -U pip setuptools wheel
	.venv-tts/bin/pip install -r requirements.txt
	.venv-tts/bin/pip install -r requirements-dev.txt

install:
	.venv-tts/bin/pip install -r requirements.txt

dev:
	.venv-tts/bin/pip install -r requirements-dev.txt

test:
	.venv-tts/bin/pytest src/tests/ -c src/tests/pytest.ini --cov=src --cov-report=html

frontend:
	cd frontend && npm run build

frontend-test:
	cd frontend && npm test && npm run build && npx playwright test
	@if grep -rq "Force Speak State" frontend/dist/assets/*.js; then echo "ERROR: debug panel leaked into production build"; exit 1; else echo "prod bundle: debug panel gated OK"; fi

smoke:
	@echo "Voice smoke test (needs 'make run' + Ollama/models in another terminal)"
	.venv-tts/bin/python scripts/smoke.py

quality:
	.venv-tts/bin/python scripts/quality.py $(ARGS)

demo-stt:
	.venv-tts/bin/python scripts/demo_stt.py

demo-tts:
	.venv-tts/bin/python scripts/demo_tts.py

live-stt:
	.venv-tts/bin/python scripts/live_stt.py

run:
	@bash -c 'PORT=$$(.venv-tts/bin/python -c "from src.shared.utils import get_setting; print(int(get_setting(\"ports\", \"backend\", default=8000)))" 2>/dev/null); for pid in $$(lsof -ti :$$PORT -sTCP:LISTEN 2>/dev/null); do if ps -p $$pid -o command= 2>/dev/null | grep -q "src.main"; then echo "Port $$PORT busy with an old Casper server (PID $$pid) — stopping it gracefully"; kill -TERM $$pid; sleep 2; else echo "ERROR: port $$PORT is held by an unrelated process (PID $$pid). Not touching it."; exit 1; fi; done; echo "Starting Casper daemon on port $$PORT..."; exec .venv-tts/bin/python -m src.main'

stop:
	@bash -c 'PORT=$$(.venv-tts/bin/python -c "from src.shared.utils import get_setting; print(int(get_setting(\"ports\", \"backend\", default=8000)))" 2>/dev/null); pids=$$(lsof -ti :$$PORT -sTCP:LISTEN 2>/dev/null); if [ -z "$$pids" ]; then echo "No Casper daemon running on port $$PORT."; exit 0; fi; for pid in $$pids; do if ! ps -p $$pid -o command= 2>/dev/null | grep -q "src.main"; then echo "ERROR: port $$PORT is held by an unrelated process (PID $$pid). Not touching it."; exit 1; fi; done; for pid in $$pids; do echo "Stopping Casper daemon (PID $$pid) gracefully..."; kill -TERM $$pid; done; for i in 1 2 3 4 5 6 7 8 9 10; do alive=""; for pid in $$pids; do if kill -0 $$pid 2>/dev/null; then alive=$$pid; break; fi; done; [ -z "$$alive" ] && break; sleep 1; done; for pid in $$pids; do if kill -0 $$pid 2>/dev/null; then echo "Still running after 10s — sending SIGKILL"; kill -9 $$pid; fi; done; echo "Casper daemon stopped."'

budget:
	.venv-tts/bin/python scripts/measure_resources.py --during idle

budget-baseline:
	.venv-tts/bin/python scripts/measure_resources.py --save-baseline

lint:
	.venv-tts/bin/ruff check src/
	.venv-tts/bin/mypy src/

format:
	.venv-tts/bin/black src/
	.venv-tts/bin/isort src/

menubar: ## Build build/Casper.app, the menu bar window and reminder notifications
	mkdir -p build/Casper.app/Contents/MacOS
	cp macos/Info.plist build/Casper.app/Contents/Info.plist
	swiftc -O macos/CasperMenuBar.swift -o build/Casper.app/Contents/MacOS/Casper
	codesign --force --sign - build/Casper.app

clean:
	rm -rf build/ dist/ *.egg-info .pytest_cache .mypy_cache .ruff_cache htmlcov
	find src -type d -name __pycache__ -prune -exec rm -rf {} +

docker-up:
	docker compose -f docker/docker-compose.yml up --build