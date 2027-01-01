"""Layer 6: Abstract base class for all specialist agents."""

from __future__ import annotations

import abc
import logging

from src.shared.logging_config import get_logger


class BaseAgent(abc.ABC):
    """Interface every specialist agent implements."""

    agent_name: str = "base"

    def __init__(self) -> None:
        self.logger: logging.Logger = get_logger(f"casper.l6.{self.agent_name}")

    @abc.abstractmethod
    def run(self, task: str) -> str:
        """Execute the given task and return a textual result."""
        raise NotImplementedError
