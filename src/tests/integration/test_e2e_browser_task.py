"""Integration test: browser automation entry point."""

from __future__ import annotations

import pytest

from src.l6_agents.browser_agent import BrowserAgent, parse_task


@pytest.mark.integration
class TestE2EBrowserTask:
    def test_browser_agent_returns_acknowledgement(self):
        agent = BrowserAgent()
        result = agent.run("visit example.com")
        assert isinstance(result, str)
        assert len(result) > 0


@pytest.mark.integration
class TestMultiwordClickTarget:
    @pytest.mark.asyncio
    async def test_multiword_click_target_resolves_on_a_real_page(self):
        from playwright.async_api import async_playwright

        agent = BrowserAgent()
        actions = parse_task("click the search box")
        assert [a.kind for a in actions] == ["click", "extract"]
        assert actions[0].value == "search box"

        async with async_playwright() as playwright:
            browser = await playwright.chromium.launch(channel="chrome", headless=True)
            try:
                page = await browser.new_page()
                await page.set_content(
                    "<button onclick=\"document.getElementById('out').textContent='clicked'\">"
                    "search box</button><div id='out'>idle</div>"
                )
                result = await agent._execute(page, actions[0])
                outcome = await page.locator("#out").inner_text()
            finally:
                await browser.close()

        assert result == "Clicked 'search box'"
        assert outcome == "clicked"
