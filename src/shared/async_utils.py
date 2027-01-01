"""asyncio patterns: gather and timeout wrappers."""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable
from typing import Any, TypeVar

T = TypeVar("T")


async def run_with_timeout(
    coro: Awaitable[T], timeout_s: float, *, default: T | None = None
) -> T | None:
    """Await ``coro`` with a timeout, returning ``default`` on timeout."""
    try:
        return await asyncio.wait_for(coro, timeout=timeout_s)
    except TimeoutError:
        return default


async def gather_with_concurrency(
    concurrency: int,
    coros: list[Awaitable[T]],
) -> list[Any]:
    """Gather coroutines while limiting simultaneous execution."""
    semaphore = asyncio.Semaphore(concurrency)

    async def _run(coro: Awaitable[T]) -> Any:
        async with semaphore:
            return await coro

    return await asyncio.gather(*(_run(c) for c in coros), return_exceptions=True)


async def retry_async(
    fn: Callable[[], Awaitable[T]],
    attempts: int = 3,
    delay_s: float = 0.5,
) -> T:
    """Retry an async call up to ``attempts`` times with backoff."""
    last_exc: Exception | None = None
    for i in range(attempts):
        try:
            return await fn()
        except Exception as exc:  # noqa: BLE001
            last_exc = exc
            if i < attempts - 1:
                await asyncio.sleep(delay_s * (2**i))
    assert last_exc is not None
    raise last_exc
