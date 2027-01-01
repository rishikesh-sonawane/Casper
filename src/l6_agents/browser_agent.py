"""Layer 6: Browser Agent (Playwright automation, system Chrome).

A small, deterministic action loop: parse the user's task into safe
actions (navigate / click / fill / press / screenshot / extract), execute
them through Playwright, and return an observation for the supervisor to
summarize. No cloud services, no extra model downloads, no browser-use
agent runtime required.
"""

from __future__ import annotations

import asyncio
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from src.l6_agents.base_agent import BaseAgent
from src.shared.logging_config import get_logger

try:
    from playwright.async_api import async_playwright
except ImportError:  # pragma: no cover
    async_playwright = None  # type: ignore[assignment]

logger = get_logger("casper.l6.browser")

_URL_RE = re.compile(r"https?://[^\s\"'<>]+", re.IGNORECASE)
_BARE_DOMAIN_RE = re.compile(r"\b(?:[a-z0-9](?:[a-z0-9-]*[a-z0-9])?\.)+[a-z]{2,}\b", re.IGNORECASE)
# An action's target ends at a comma, "and" or "then", or at the end of
# the task, so "click submit and then screenshot" stops the click at
# "submit" instead of swallowing the rest of the sentence.
_CLAUSE_BOUNDARY = r"(?=\s*(?:,|\band\b|\bthen\b|$))"
_CLICK_RE = re.compile(
    r"\bclick\s+(?:\"([^\"]+)\"|'([^']+)'|(.+?))" + _CLAUSE_BOUNDARY,
    re.IGNORECASE,
)
_FILL_RE = re.compile(
    r"\b(?:type|fill)\s+(?:\"([^\"]+)\"|'([^']+)'|(.+?))\s+into\s+"
    r"(?:\"([^\"]+)\"|'([^']+)'|(.*?))" + _CLAUSE_BOUNDARY,
    re.IGNORECASE,
)
_FILL_WITH_RE = re.compile(
    r"\bfill\s+(?:\"([^\"]+)\"|'([^']+)'|(.*?))\s+with\s+"
    r"(?:\"([^\"]+)\"|'([^']+)'|(.*?))" + _CLAUSE_BOUNDARY,
    re.IGNORECASE,
)
_PRESS_RE = re.compile(r"\bpress\s+([A-Za-z0-9]+)\b", re.IGNORECASE)
_SCREENSHOT_RE = re.compile(r"\bscreenshot\b", re.IGNORECASE)
_MAX_TEXT_CHARS = 2500
_TIMEOUT_MS = 10000


@dataclass(frozen=True)
class BrowserAction:
    kind: str  # goto | click | fill | press | screenshot | extract
    value: str = ""
    target: str = ""


def _clean_url(raw: str) -> str:
    return raw.rstrip(".,;:!?)]}")


_ARTICLE_RE = re.compile(r"^(?:the|a|an)\s+", re.IGNORECASE)


def _strip_leading_article(value: str) -> str:
    """Drop a leading article: "click the search box" -> "search box"."""
    return _ARTICLE_RE.sub("", value, count=1)


def extract_web_target(task: str) -> str | None:
    """The first web target in the task: an http(s) URL, or a bare domain."""
    if not task:
        return None
    url_match = _URL_RE.search(task)
    if url_match:
        return _clean_url(url_match.group(0))
    domain_match = _BARE_DOMAIN_RE.search(task)
    if domain_match:
        return "https://" + _clean_url(domain_match.group(0))
    return None


def parse_task(task: str) -> list[BrowserAction]:
    """Turn a natural-language task into an ordered, safe action list."""
    actions: list[BrowserAction] = []
    url = extract_web_target(task)
    if url:
        actions.append(BrowserAction(kind="goto", value=url))

    for match in _FILL_RE.finditer(task):
        value = next((g for g in match.group(1, 2, 3) if g), "")
        target = next((g for g in match.group(4, 5, 6) if g), "")
        if match.group(6) is not None:
            target = _strip_leading_article(target)
        if value and target:
            actions.append(BrowserAction(kind="fill", value=value, target=target))
    for match in _FILL_WITH_RE.finditer(task):
        target = next((g for g in match.group(1, 2, 3) if g), "")
        value = next((g for g in match.group(4, 5, 6) if g), "")
        if match.group(3) is not None:
            target = _strip_leading_article(target)
        if value and target:
            actions.append(BrowserAction(kind="fill", value=value, target=target))

    for match in _CLICK_RE.finditer(task):
        if match.group(3) is not None:
            value = _strip_leading_article(match.group(3))
        else:
            value = next((g for g in match.group(1, 2) if g), "")
        value = value.strip(" ,.")
        if value:
            actions.append(BrowserAction(kind="click", value=value))

    for match in _PRESS_RE.finditer(task):
        actions.append(BrowserAction(kind="press", value=match.group(1)))

    if _SCREENSHOT_RE.search(task):
        actions.append(BrowserAction(kind="screenshot"))

    if actions:
        actions.append(BrowserAction(kind="extract"))
    return actions


class BrowserAgent(BaseAgent):
    agent_name = "browser"

    def __init__(self, headless: bool = True) -> None:
        super().__init__()
        self.headless = headless

    async def arun(self, task: str) -> str:
        """Execute the task with Playwright; never raise to the caller."""
        actions = parse_task(task)
        if not actions:
            return (
                "Browser agent needs an http(s) URL or an action "
                "(click / type / fill / press / screenshot)."
            )
        if async_playwright is None:
            logger.warning("playwright not installed")
            return "Browser automation unavailable (playwright not installed)."

        observations: list[str] = []
        try:
            async with async_playwright() as playwright:
                browser = await playwright.chromium.launch(channel="chrome", headless=self.headless)
                page = await browser.new_page()
                page.set_default_timeout(_TIMEOUT_MS)
                for action in actions:
                    line = await self._execute(page, action)
                    if line:
                        observations.append(line)
                await browser.close()
        except Exception as exc:  # noqa: BLE001 — agent must degrade gracefully
            logger.error("Browser automation failed: %s", exc)
            observations.append(f"Browser automation failed: {exc}")
        return "\n".join(observations)

    async def _execute(self, page: Any, action: BrowserAction) -> str:
        try:
            if action.kind == "goto":
                await page.goto(action.value, wait_until="domcontentloaded")
                return f"Opened {action.value}"
            if action.kind == "click":
                await page.get_by_text(action.value, exact=False).first.click()
                return f"Clicked '{action.value}'"
            if action.kind == "fill":
                loc = page.locator(action.target)
                if await loc.count() == 0:
                    loc = page.get_by_text(action.target, exact=False)
                await loc.fill(action.value)
                return f"Filled {action.target}"
            if action.kind == "press":
                await page.keyboard.press(action.value)
                return f"Pressed {action.value}"
            if action.kind == "screenshot":
                folder = Path(__file__).resolve().parents[2] / "sandbox" / "artifacts"
                folder.mkdir(parents=True, exist_ok=True)
                path = folder / "browser.png"
                await page.screenshot(path=str(path))
                return f"Screenshot saved to {path}"
            if action.kind == "extract":
                title = await page.title()
                text = (await page.locator("body").inner_text())[:_MAX_TEXT_CHARS]
                return f"Page: {title} ({page.url})\n{text}"
        except Exception as exc:  # noqa: BLE001 — one bad action must not kill the loop
            logger.warning("Browser action %s failed: %s", action.kind, exc)
            return f"Action {action.kind} failed: {exc}"
        return ""

    def run(self, task: str) -> str:
        """Sync wrapper for the BaseAgent contract."""
        try:
            asyncio.get_running_loop()
        except RuntimeError:
            return asyncio.run(self.arun(task))
        # Called from async code: use a worker so the event loop stays free.
        import concurrent.futures

        with concurrent.futures.ThreadPoolExecutor(max_workers=1) as pool:
            return pool.submit(asyncio.run, self.arun(task)).result()
