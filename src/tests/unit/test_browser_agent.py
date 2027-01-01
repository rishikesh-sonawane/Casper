"""Unit tests for the browser agent's task planning and execution (A3)."""

from __future__ import annotations

from pathlib import Path

import pytest

from src.l6_agents.browser_agent import BrowserAction, BrowserAgent, parse_task


class TestParseTask:
    def test_url_becomes_goto_and_extract(self):
        actions = parse_task("Open https://example.com/page and tell me what it says")
        assert actions == [
            BrowserAction(kind="goto", value="https://example.com/page"),
            BrowserAction(kind="extract"),
        ]

    def test_click_and_type_actions(self):
        actions = parse_task(
            'Go to https://example.com, click "Sign in", then type "casper" into "#user"'
        )
        assert actions[0].kind == "goto"
        assert BrowserAction(kind="click", value="Sign in") in actions
        assert BrowserAction(kind="fill", target="#user", value="casper") in actions
        assert actions[-1].kind == "extract"

    def test_press_and_screenshot_actions(self):
        actions = parse_task("press Enter then take a screenshot")
        assert BrowserAction(kind="press", value="Enter") in actions
        assert BrowserAction(kind="screenshot") in actions

    def test_click_strips_the_leading_article(self):
        actions = parse_task("click the search box")
        assert actions == [
            BrowserAction(kind="click", value="search box"),
            BrowserAction(kind="extract"),
        ]

    def test_click_stops_at_and_then(self):
        actions = parse_task("click submit and then screenshot")
        assert BrowserAction(kind="click", value="submit") in actions
        assert BrowserAction(kind="screenshot") in actions

    def test_click_does_not_swallow_trailing_clause(self):
        actions = parse_task("click the login button and type a into search")
        assert BrowserAction(kind="click", value="login button") in actions
        assert BrowserAction(kind="fill", value="a", target="search") in actions

    def test_type_into_multiword_target(self):
        actions = parse_task("type hello into the search box")
        assert BrowserAction(kind="fill", value="hello", target="search box") in actions

    def test_fill_with_multiword_target(self):
        actions = parse_task("fill search box with hello")
        assert BrowserAction(kind="fill", value="hello", target="search box") in actions

    def test_unsafe_urls_rejected(self):
        assert parse_task("open file:///etc/passwd") == []
        assert parse_task("open javascript:alert(1)") == []
        assert parse_task("tell me a joke") == []

    def test_trailing_punctuation_stripped_from_url(self):
        actions = parse_task("Open https://example.com/docs.")
        assert actions[0].value == "https://example.com/docs"

    def test_bare_domain_becomes_https_goto(self):
        actions = parse_task("open example.com and tell me the page title")
        assert actions == [
            BrowserAction(kind="goto", value="https://example.com"),
            BrowserAction(kind="extract"),
        ]

    def test_extract_web_target_prefers_the_url(self):
        from src.l6_agents.browser_agent import extract_web_target

        assert extract_web_target("open example.com and open https://other.org") == (
            "https://other.org"
        )
        assert extract_web_target("open example.com") == "https://example.com"
        assert extract_web_target("open file:///etc/passwd") is None
        assert extract_web_target("tell me a joke") is None


class TestBrowserAgentRun:
    @pytest.mark.asyncio
    async def test_arun_executes_actions_with_fake_browser(self, monkeypatch):
        agent = BrowserAgent()

        class FakeLocator:
            def __init__(self, page: FakePage, selector: str) -> None:
                self.page = page
                self.selector = selector

            @property
            def first(self) -> FakeLocator:
                return self

            async def click(self, **kwargs) -> None:
                self.page.clicked.append(self.selector)

            async def fill(self, value: str, **kwargs) -> None:
                self.page.clicked.append(f"fill:{self.selector}={value}")

            async def inner_text(self, **kwargs) -> str:
                return "Example text here"

            async def count(self) -> int:
                return 1

        class FakeKeyboard:
            def __init__(self, page: FakePage) -> None:
                self.page = page

            async def press(self, key: str) -> None:
                self.page.clicked.append(f"press:{key}")

        class FakePage:
            def __init__(self) -> None:
                self.visited: list[str] = []
                self.clicked: list[str] = []
                self.keyboard = FakeKeyboard(self)

            def set_default_timeout(self, ms: int) -> None:
                pass

            async def goto(self, url: str, **kwargs) -> None:
                self.visited.append(url)

            @property
            def url(self) -> str:
                return self.visited[-1] if self.visited else ""

            async def title(self) -> str:
                return "Example Domain"

            def get_by_text(self, value: str, **kwargs) -> FakeLocator:
                return FakeLocator(self, value)

            def locator(self, selector: str) -> FakeLocator:
                return FakeLocator(self, selector)

            async def screenshot(self, path: str) -> None:
                Path(path).write_bytes(b"png")

        fake_page = FakePage()

        class FakeBrowser:
            async def new_page(self):
                return fake_page

            async def close(self) -> None:
                pass

        class FakeChromium:
            async def launch(self, **kwargs):
                return FakeBrowser()

        class FakePlaywright:
            chromium = FakeChromium()

            async def __aenter__(self):
                return self

            async def __aexit__(self, *args):
                return None

        monkeypatch.setattr(
            "src.l6_agents.browser_agent.async_playwright", lambda: FakePlaywright()
        )
        result = await agent.arun("Open https://example.com, click Sign in")
        assert fake_page.visited == ["https://example.com"]
        assert "Sign in" in fake_page.clicked
        assert "Example text here" in result
        assert "Example Domain" in result

    @pytest.mark.asyncio
    async def test_arun_never_raises_on_browser_failure(self, monkeypatch):
        def boom():
            raise RuntimeError("no chrome")

        monkeypatch.setattr("src.l6_agents.browser_agent.async_playwright", boom)
        result = await BrowserAgent().arun("Open https://example.com")
        assert "unavailable" in result.lower() or "failed" in result.lower()


class TestFillTargetFallback:
    @pytest.mark.asyncio
    async def test_fill_uses_text_match_when_locator_has_no_match(self):
        from src.l6_agents.browser_agent import BrowserAction, BrowserAgent

        calls: list[tuple[str, str]] = []

        class FakeLocator:
            def __init__(self, selector: str, count: int) -> None:
                self.selector = selector
                self._count = count

            async def count(self) -> int:
                return self._count

            async def fill(self, value: str, **kwargs) -> None:
                calls.append((self.selector, value))

        class FakePage:
            def locator(self, selector: str) -> FakeLocator:
                return FakeLocator(selector, count=0)

            def get_by_text(self, value: str, **kwargs) -> FakeLocator:
                return FakeLocator(value, count=1)

        agent = BrowserAgent()
        action = BrowserAction(kind="fill", value="hello", target="search box")
        result = await agent._execute(FakePage(), action)
        assert result == "Filled search box"
        assert calls == [("search box", "hello")]


class TestBrowserRoute:
    def test_browser_route_awaits_the_agent(self, monkeypatch):
        from src.l5_orchestration.conductor import Conductor

        class FakeAgent:
            async def arun(self, task: str) -> str:
                return f"observed: {task}"

        monkeypatch.setattr("src.l6_agents.browser_agent.BrowserAgent", lambda: FakeAgent())
        result = Conductor().run("open https://example.com", "browser")
        assert result["final_output"] == "observed: open https://example.com"
