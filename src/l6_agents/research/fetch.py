"""Research fetch: a static HTTP read first, the one browser slot only if needed.

A page is fetched statically (TLS-impersonating HTTP, no browser) and only when
the result is an empty JS shell does the browser run — one page at a time, then
it closes. Research is the one route allowed to spend a browser, so the slot is
a module-level semaphore: parallel research turns queue instead of launching a
second Chromium and doubling the memory bill.
"""

from __future__ import annotations

import logging
import threading
import time
from dataclasses import dataclass
from typing import Any
from urllib.parse import urlsplit

from src.shared import progress
from src.shared.logging_config import get_logger
from src.shared.utils import get_setting

logger: logging.Logger = get_logger("casper.l6.research.fetch")

# One browser at a time, process wide.
_BROWSER_SLOT = threading.Semaphore(1)


@dataclass
class FetchedPage:
    """A page as it came off the wire, before extraction."""

    url: str
    final_url: str = ""
    status: int = 0
    html: str = ""
    engine: str = ""
    elapsed_ms: float = 0.0
    title: str = ""
    error: str = ""

    @property
    def ok(self) -> bool:
        return bool(self.html) and not self.error

    def to_dict(self) -> dict[str, Any]:
        return {
            "url": self.url,
            "status": self.status,
            "engine": self.engine,
            "elapsed_ms": round(self.elapsed_ms, 1),
            "chars": len(self.html),
            "error": self.error,
        }


def _setting(*keys: str, default: Any = None) -> Any:
    return get_setting("research", "fetch", *keys, default=default)


def _user_agent() -> str:
    return str(_setting("user_agent", default="Casper/0.1 (local personal assistant)"))


def _max_bytes() -> int:
    return int(_setting("max_bytes", default=3_000_000))


def fetch_static(url: str, *, timeout_s: float) -> FetchedPage:
    """Read a page without a browser."""
    started = time.monotonic()
    try:
        from curl_cffi import requests as cffi_requests

        response = cffi_requests.get(
            url,
            impersonate="chrome",
            timeout=timeout_s,
            headers={"User-Agent": _user_agent()},
            allow_redirects=True,
        )
        html = response.text[: _max_bytes()]
        return FetchedPage(
            url=url,
            final_url=str(response.url),
            status=int(response.status_code),
            html=html if int(response.status_code) < 400 else "",
            engine="static",
            elapsed_ms=(time.monotonic() - started) * 1000,
            error="" if int(response.status_code) < 400 else f"HTTP {response.status_code}",
        )
    except Exception as exc:  # noqa: BLE001 — a failed fetch is an outcome, not a crash
        return FetchedPage(
            url=url,
            engine="static",
            elapsed_ms=(time.monotonic() - started) * 1000,
            error=f"{type(exc).__name__}: {exc}",
        )


def fetch_browser(url: str, *, timeout_s: float) -> FetchedPage:
    """Render a JS-heavy page in the shared browser slot, then close it."""
    started = time.monotonic()
    deadline_s = int(max(1.0, timeout_s) * 1000)
    acquired = _BROWSER_SLOT.acquire(timeout=timeout_s)
    if not acquired:
        return FetchedPage(
            url=url,
            engine="browser",
            elapsed_ms=(time.monotonic() - started) * 1000,
            error="browser slot busy",
        )
    try:
        from playwright.sync_api import sync_playwright

        with sync_playwright() as playwright:
            browser = playwright.chromium.launch(headless=True)
            try:
                page = browser.new_page(user_agent=_user_agent())
                page.set_default_timeout(deadline_s)
                response = page.goto(url, timeout=deadline_s, wait_until="domcontentloaded")
                html = page.content()[: _max_bytes()]
                status = int(response.status) if response is not None else 0
                return FetchedPage(
                    url=url,
                    final_url=page.url,
                    status=status,
                    html=html,
                    engine="browser",
                    elapsed_ms=(time.monotonic() - started) * 1000,
                )
            finally:
                browser.close()
    except Exception as exc:  # noqa: BLE001
        return FetchedPage(
            url=url,
            engine="browser",
            elapsed_ms=(time.monotonic() - started) * 1000,
            error=f"{type(exc).__name__}: {exc}",
        )
    finally:
        _BROWSER_SLOT.release()


def fetch_page(url: str, *, timeout_s: float | None = None) -> FetchedPage:
    """Fetch one page, escalating to the browser when the HTML is an empty shell.

    The test is on the raw HTML, not on extracted text: a 20 KB document whose
    readability is poor still says more than a rendered copy of it, and a
    browser launch costs seconds and hundreds of megabytes.
    """
    timeout = float(timeout_s or _setting("timeout_s", default=20))
    page = fetch_static(url, timeout_s=timeout)
    if page.ok and len(page.html) >= int(_setting("min_static_chars", default=400)):
        return page
    if not _setting("browser", default=True):
        return page
    logger.info(
        "Static fetch of %s was an empty shell (%s); using the browser", url, page.error or "empty"
    )
    rendered = fetch_browser(url, timeout_s=timeout)
    if rendered.ok and len(rendered.html) > len(page.html):
        return rendered
    # The browser did no better: keep the static page, or the browser's error.
    return page if page.ok else rendered


def fetch_pages(
    urls: list[str], *, timeout_s: float | None = None, max_pages: int | None = None
) -> list[FetchedPage]:
    """Fetch up to ``max_pages`` (default ``research.fetch.max_pages``) URLs, one at a time."""
    limit = int(max_pages if max_pages is not None else _setting("max_pages", default=5))
    pages: list[FetchedPage] = []
    for number, url in enumerate(urls[:limit], 1):
        site = (urlsplit(url).hostname or url).removeprefix("www.")
        progress.report("reading", number=number, total=min(limit, len(urls)), site=site)
        page = fetch_page(url, timeout_s=timeout_s)
        logger.info(
            "Fetched %s [%s] status=%s chars=%d error=%s",
            url,
            page.engine,
            page.status,
            len(page.html),
            page.error,
        )
        pages.append(page)
    return pages


__all__ = ["FetchedPage", "fetch_browser", "fetch_page", "fetch_pages", "fetch_static"]
