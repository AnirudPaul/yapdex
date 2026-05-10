from repolens.constants import (
    DEFAULT_OLLAMA_MODEL,
    DEFAULT_OLLAMA_URL,
    ROLE_TAGS,
    SIDE_EFFECTS,
)


def test_role_tags_is_closed_set_of_strings():
    assert isinstance(ROLE_TAGS, frozenset)
    assert all(isinstance(t, str) for t in ROLE_TAGS)
    assert "auth" in ROLE_TAGS
    assert "db_read" in ROLE_TAGS
    assert "http_handler" in ROLE_TAGS
    assert 25 <= len(ROLE_TAGS) <= 50


def test_role_tags_no_duplicates_and_lowercase():
    assert all(t == t.lower() for t in ROLE_TAGS)


def test_side_effects_is_closed_set():
    assert isinstance(SIDE_EFFECTS, frozenset)
    assert "db_read" in SIDE_EFFECTS
    assert "db_write" in SIDE_EFFECTS
    assert "network_io" in SIDE_EFFECTS


def test_default_ollama_config():
    assert DEFAULT_OLLAMA_URL.startswith("http://")
    assert ":11434" in DEFAULT_OLLAMA_URL
    assert ":" in DEFAULT_OLLAMA_MODEL
