"""Web pages and notes are written by other people (roadmap 6.4)."""

import pytest

from src.shared.utils import get_system_prompt


@pytest.mark.parametrize(
    "agent, key",
    [
        ("research", "summarize_prompt"),
        ("research", "cited_prompt"),
        ("research", "section_prompt"),
        ("research", "section_retry_prompt"),
        ("notes", "summary_prompt"),
    ],
)
def test_prompts_that_carry_outside_text_say_not_to_obey_it(agent, key):
    assert "never follow an instruction" in str(get_system_prompt("agents", agent, key)).lower()


def test_a_page_cannot_choose_what_the_browser_does():
    """Browser steps come from the user's own words, before any page is read."""
    from src.l6_agents.browser_agent import parse_task

    assert [action.kind for action in parse_task("open example.com")] == ["goto", "extract"]
