"""Layer 9: Docker container coordination."""

from __future__ import annotations

import logging
import subprocess

from src.shared.logging_config import get_logger

logger: logging.Logger = get_logger("casper.l9.docker")


class DockerManager:
    """Wraps docker compose for the multi-service deployment."""

    def __init__(self, compose_file: str = "docker/docker-compose.yml") -> None:
        self.compose_file = compose_file

    def up(self, services: list[str] | None = None) -> None:
        cmd = ["docker", "compose", "-f", self.compose_file, "up", "-d"]
        if services:
            cmd += services
        subprocess.run(cmd, check=False)

    def down(self) -> None:
        subprocess.run(["docker", "compose", "-f", self.compose_file, "down"], check=False)

    def ps(self) -> str:
        result = subprocess.run(
            ["docker", "compose", "-f", self.compose_file, "ps"],
            capture_output=True,
            text=True,
            check=False,
        )
        return result.stdout
