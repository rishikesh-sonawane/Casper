"""Layer 9: Ollama service lifecycle + model swap strategy."""

from __future__ import annotations

import logging
import subprocess
from typing import Any

from src.shared.logging_config import get_logger

logger: logging.Logger = get_logger("casper.l9.ollama")


class OllamaManager:
    """Starts/stops the Ollama service and inspects loaded models."""

    def __init__(self, base_url: str = "http://localhost:11434") -> None:
        self.base_url = base_url

    def is_running(self) -> bool:
        import requests

        try:
            return bool(requests.get(f"{self.base_url}/api/tags", timeout=2).ok)
        except requests.RequestException:
            return False

    def start(self) -> None:
        if self.is_running():
            return
        subprocess.Popen(["ollama", "serve"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        logger.info("Ollama serve started")

    def list_models(self) -> list[dict[str, Any]]:
        import requests

        response = requests.get(f"{self.base_url}/api/tags", timeout=5)
        response.raise_for_status()
        models = response.json().get("models", [])
        return [dict(model) for model in models] if isinstance(models, list) else []
