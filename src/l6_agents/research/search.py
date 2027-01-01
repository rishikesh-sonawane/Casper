"""Research search: SearXNG first, ddgs second, a keyed vendor when configured.

The providers are ordered by ``research.search.providers``, and a provider that
is missing, unreachable or returns nothing hands the query to the next one, so
research never depends on a single backend being alive. Every hit keeps the
provider that found it: a source list that cannot say where an answer came from
is not a citation.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Any
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

import requests

from src.l6_agents.research import searxng_service
from src.shared.logging_config import get_logger
from src.shared.utils import get_env, get_setting

logger: logging.Logger = get_logger("casper.l6.research.search")

# Tracking parameters that make the same page look like two sources.
_TRACKING_PARAMS = {
    "utm_source",
    "utm_medium",
    "utm_campaign",
    "utm_term",
    "utm_content",
    "gclid",
    "fbclid",
    "ref",
    "ref_src",
}
# Fetching these wastes a page slot: trafilatura cannot read them, and the
# answer would cite a link nobody can open as text.
_NON_ARTICLE_SUFFIXES = (
    ".pdf",
    ".zip",
    ".gz",
    ".dmg",
    ".exe",
    ".mp3",
    ".mp4",
    ".png",
    ".jpg",
    ".jpeg",
    ".gif",
    ".webp",
    ".svg",
    ".ico",
)


class SearchUnavailable(RuntimeError):
    """No configured provider returned a usable result."""


@dataclass(frozen=True)
class SearchHit:
    """One result from one provider, before any page is fetched."""

    title: str
    url: str
    snippet: str
    provider: str
    score: float = 0.0

    def to_source(self) -> dict[str, Any]:
        return {"title": self.title, "url": self.url, "confidence": round(self.score, 2)}


def normalize_url(url: str) -> str:
    """The identity of a page: no fragment, no tracking, no trailing slash."""
    parts = urlsplit(url.strip())
    if parts.scheme not in ("http", "https") or not parts.netloc:
        return ""
    query = urlencode(
        [(key, value) for key, value in parse_qsl(parts.query) if key not in _TRACKING_PARAMS]
    )
    path = parts.path.rstrip("/") or "/"
    return urlunsplit((parts.scheme, parts.netloc.lower(), path, query, ""))


def is_article_url(url: str) -> bool:
    """Can this URL plausibly be read as text?"""
    lowered = normalize_url(url).lower()
    return bool(lowered) and not lowered.split("?")[0].endswith(_NON_ARTICLE_SUFFIXES)


def _setting(*keys: str, default: Any = None) -> Any:
    return get_setting("research", "search", *keys, default=default)


def searxng_search(
    query: str,
    *,
    max_results: int,
    base_url: str | None = None,
    timeout_s: float | None = None,
    language: str | None = None,
) -> list[SearchHit]:
    """Query the local SearXNG container's JSON API."""
    base = str(base_url or _setting("searxng", "base_url", default="http://127.0.0.1:8081"))
    params: dict[str, str | int] = {
        "q": query,
        "format": "json",
        "count": max_results,
        "language": str(language or _setting("language", default="en")),
        "safesearch": 0,
    }
    response = requests.get(
        f"{base.rstrip('/')}/search",
        params=params,
        timeout=float(timeout_s or _setting("timeout_s", default=8)),
    )
    response.raise_for_status()
    payload = response.json()
    hits: list[SearchHit] = []
    for item in payload.get("results", []):
        url = normalize_url(str(item.get("url", "")))
        if not url or not is_article_url(url):
            continue
        title = str(item.get("title", "")).strip() or url
        hits.append(
            SearchHit(
                title=title,
                url=url,
                snippet=str(item.get("content", "")).strip(),
                provider="searxng",
                score=float(item.get("score") or 0.0),
            )
        )
    unresponsive = payload.get("unresponsive_engines") or []
    if unresponsive:
        logger.info("SearXNG engines unresponsive: %s", unresponsive)
    return hits[:max_results]


def ddgs_search(query: str, *, max_results: int) -> list[SearchHit]:
    """Keyless fallback: DuckDuckGo's package, used when SearXNG is down."""
    try:
        from ddgs import DDGS
        from ddgs.exceptions import DDGSException
    except ImportError:  # pragma: no cover — ddgs is a declared dependency
        logger.warning("ddgs is not installed; search has no keyless fallback")
        return []
    hits: list[SearchHit] = []
    with DDGS() as client:
        # The same query often finds nothing once and five pages the next time.
        for attempt in (1, 2):
            try:
                results = client.text(query, max_results=max_results)
            except DDGSException as exc:
                # ddgs raises for an empty result set; callers retry with simpler terms.
                if "No results found" not in str(exc):
                    raise
                results = []
            if results or attempt == 2:
                break
        for position, item in enumerate(results):
            url = normalize_url(str(item.get("href", "")))
            if not url or not is_article_url(url):
                continue
            hits.append(
                SearchHit(
                    title=str(item.get("title", "")).strip() or url,
                    url=url,
                    snippet=str(item.get("body", "")).strip(),
                    provider="ddgs",
                    # ddgs does not rank; the order it returns is the ranking.
                    score=max(0.0, 1.0 - position * 0.1),
                )
            )
    return hits[:max_results]


def _dig(payload: Any, path: str) -> Any:
    """Read a dotted path out of a vendor response, e.g. ``data.items``."""
    node = payload
    for key in [part for part in path.split(".") if part]:
        if isinstance(node, dict):
            node = node.get(key)
        elif isinstance(node, list):
            try:
                node = node[int(key)]
            except (IndexError, ValueError):
                return None
        else:
            return None
    return node


def vendor_search(query: str, *, max_results: int) -> list[SearchHit]:
    """Adapter slot for a keyed search API. Silent unless one is configured."""
    vendor = _setting("vendor", default={}) or {}
    if not vendor.get("enabled"):
        return []
    api_key = get_env(str(vendor.get("api_key_env", "")), "")
    endpoint = str(vendor.get("endpoint", ""))
    if not api_key or not endpoint:
        logger.info("Vendor search is enabled but has no key or endpoint; skipping")
        return []
    name = str(vendor.get("name") or "vendor")
    params: dict[str, str | int] = {"q": query, "count": max_results}
    response = requests.get(
        endpoint,
        params=params,
        headers={"X-API-KEY": api_key},
        timeout=float(_setting("timeout_s", default=8)),
    )
    response.raise_for_status()
    items = _dig(response.json(), str(vendor.get("results_path", "results") or "results"))
    hits: list[SearchHit] = []
    for item in items or []:
        if not isinstance(item, dict):
            continue
        url = normalize_url(str(item.get("url") or item.get("link") or ""))
        if not url or not is_article_url(url):
            continue
        hits.append(
            SearchHit(
                title=str(item.get("title", "")).strip() or url,
                url=url,
                snippet=str(item.get("snippet") or item.get("description") or "").strip(),
                provider=name,
            )
        )
    return hits[:max_results]


def _provider(name: str) -> Any:
    """Resolve a provider by config name (looked up per call so it stays patchable)."""
    return {
        "searxng": searxng_search,
        "ddgs": ddgs_search,
        "vendor": vendor_search,
    }.get(name)


def search(
    query: str,
    *,
    max_results: int | None = None,
    providers: list[str] | None = None,
) -> list[SearchHit]:
    """Search with the configured provider chain and dedupe what comes back.

    Raises :class:`SearchUnavailable` only when every provider failed outright;
    a provider that answers with nothing is just one that found nothing.
    """
    query = query.strip()
    if not query:
        return []
    limit = int(max_results or _setting("max_results", default=8))
    order = providers or list(_setting("providers", default=["searxng", "ddgs"]) or [])
    failures: list[str] = []
    for name in order:
        provider = _provider(name)
        if provider is None:
            logger.warning("Unknown search provider %r", name)
            continue
        if name == "searxng":
            searxng_service.ensure_running()
        try:
            hits = provider(query, max_results=limit)
        except Exception as exc:  # noqa: BLE001 — one dead provider is not fatal
            logger.warning("Search provider %s failed: %s", name, exc)
            failures.append(f"{name}: {exc}")
            continue
        if hits:
            logger.info("Search %r: %d hits from %s", query, len(hits), name)
            return dedupe(hits, limit)
        logger.info("Search provider %s returned no usable hits for %r", name, query)
    if failures and len(failures) == len(order):
        raise SearchUnavailable("; ".join(failures))
    return []


def dedupe(hits: list[SearchHit], limit: int) -> list[SearchHit]:
    """Keep the best-ranked hit per page, preserving provider order."""
    best: dict[str, SearchHit] = {}
    for hit in hits:
        current = best.get(hit.url)
        if current is None or hit.score > current.score:
            best[hit.url] = hit
    ordered = sorted(best.values(), key=lambda hit: hit.score, reverse=True)
    return ordered[:limit]


__all__ = [
    "SearchHit",
    "SearchUnavailable",
    "ddgs_search",
    "dedupe",
    "is_article_url",
    "normalize_url",
    "search",
    "searxng_search",
    "vendor_search",
]
