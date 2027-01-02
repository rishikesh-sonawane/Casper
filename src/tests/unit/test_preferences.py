"""What the Settings page saves. conftest points the local file at a temp folder."""

from typing import Any

import pytest
import yaml

from src.shared import preferences, utils

CHOICES = {
    "address": "boss",
    "city": "Pune",
    "voice": "vivian",
    "chat": "groq",
    "coding": "groq",
    "research": "gemini",
    "local_only": False,
}


def _file() -> Any:
    return yaml.safe_load(utils.local_settings_path().read_text())


def test_saved_choices_are_read_back_and_other_lines_kept():
    before = _file()["storage"]
    preferences.save(CHOICES)
    got = preferences.read()
    assert {key: got[key] for key in CHOICES} == CHOICES
    assert _file()["storage"] == before
    # A job moved to another provider takes that provider's model with it.
    groq = utils.load_settings()["llm"]["groq"]["model"]
    assert _file()["llm"]["agents"]["coding"] == {"provider": "groq", "model": groq}


def test_an_unrelated_change_keeps_a_custom_model():
    preferences.save(CHOICES)
    local = _file()
    local["llm"]["agents"]["coding"]["model"] = "my-own-model"
    utils.local_settings_path().write_text(yaml.safe_dump(local))
    preferences.save({**CHOICES, "city": "Goa"})
    assert _file()["llm"]["agents"]["coding"]["model"] == "my-own-model"


def test_keeping_everything_here_leaves_no_way_online():
    preferences.save({**CHOICES, "local_only": True})
    llm = utils.load_settings()["llm"]
    assert llm["provider"] == "ollama" and llm["fallback_chain"] == ["ollama"]
    assert {job["provider"] for job in llm["agents"].values()} == {"ollama"}
    assert preferences.read()["local_only"]
    preferences.save(CHOICES)
    assert utils.load_settings()["llm"]["fallback_chain"] != ["ollama"]


def test_a_new_city_drops_the_old_coordinates():
    utils.local_settings_path().write_text(
        "briefing:\n  city: Goa\n  latitude: 15\n  longitude: 74\n"
    )
    preferences.save(CHOICES)
    assert "latitude" not in _file()["briefing"]


def test_the_voice_is_listed_once_whatever_its_case():
    got = preferences.read()
    assert got["voice"] in got["voices"]


def test_keys_are_never_returned(monkeypatch):
    monkeypatch.setenv("GROQ_API_KEY", "gsk_secret")
    assert "gsk_secret" not in str(preferences.read())


@pytest.mark.parametrize("coding", ["gemini", "ollama"])
def test_turning_local_only_off_saves_what_the_page_shows(coding):
    preferences.save({**CHOICES, "local_only": True})
    shown = {**preferences.read()["defaults"], "coding": coding}
    preferences.save({**preferences.read(), **shown, "local_only": False})
    after = preferences.read()
    assert {k: after[k] for k in shown} == shown and not after["local_only"]


@pytest.mark.parametrize(
    "text",
    ["ui: [unclosed\n", "hello\n", "- a\n", "ui: 5\n", "ports:\n  backend: abc\n", "", "ui:\n"],
)
def test_a_broken_file_never_stops_casper(text):
    utils.local_settings_path().write_text(text)
    shared = utils.load_yaml(utils.project_path("config", "settings.yaml"))
    settings = utils.load_settings()
    assert settings["ports"] == shared["ports"] and settings["llm"] == shared["llm"]
    assert bool(preferences.read()["problem"]) == (text not in ("", "ui:\n"))


def test_one_mistake_does_not_lose_the_other_settings():
    utils.local_settings_path().write_text("ui: 5\nbriefing:\n  city: Pune\n")
    assert preferences.read()["city"] == "Pune"
    assert "ui" in preferences.read()["problem"]


@pytest.mark.parametrize(
    "text", ["llm:\n  provider: ollama\n fallback_chain: [ollama\n", "llm: ollama\n"]
)
def test_a_broken_local_only_file_never_goes_online(text):
    path = utils.local_settings_path()
    path.write_text(text)
    assert preferences.read()["local_only"]
    preferences.save({**preferences.read(), "city": "Pune"})
    after = preferences.read()
    assert after["local_only"] and after["city"] == "Pune" and not after["problem"]
    assert path.with_name(path.name + ".broken").read_text() == text
