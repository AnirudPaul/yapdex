import json

import pytest

from repolens.semantic.prompt import (
    L2Generation,
    PromptInputs,
    build_prompt,
    parse_response,
)


def test_build_prompt_includes_signature_and_role_tags_enum():
    prompt = build_prompt(PromptInputs(
        qualified_name="pkg.auth.authenticate",
        kind="function",
        signature="def authenticate(name: str, pw: str) -> bool",
        body_text="def authenticate(name, pw):\n    return User(name).check(pw)",
        file_path="pkg/auth.py",
    ))
    assert "pkg.auth.authenticate" in prompt
    assert "auth" in prompt
    assert "db_read" in prompt
    assert "JSON" in prompt or "json" in prompt


def test_parse_response_round_trips_valid_json():
    raw = json.dumps({
        "summary": "Authenticates a user against the auth backend.",
        "role_tags": ["auth", "validator"],
        "side_effects": ["db_read"],
        "confidence": 0.9,
    })
    parsed = parse_response(raw)
    assert isinstance(parsed, L2Generation)
    assert parsed.summary == "Authenticates a user against the auth backend."
    assert parsed.role_tags == ["auth", "validator"]
    assert parsed.confidence == 0.9


def test_parse_response_drops_unknown_role_tags():
    raw = json.dumps({
        "summary": "x",
        "role_tags": ["auth", "made_up_tag", "validator"],
        "side_effects": [],
        "confidence": 0.5,
    })
    parsed = parse_response(raw)
    assert "made_up_tag" not in parsed.role_tags
    assert "auth" in parsed.role_tags


def test_parse_response_clamps_confidence():
    raw = json.dumps({
        "summary": "x", "role_tags": [], "side_effects": [],
        "confidence": 1.7,
    })
    parsed = parse_response(raw)
    assert 0.0 <= parsed.confidence <= 1.0


def test_parse_response_raises_on_missing_summary():
    raw = json.dumps({"role_tags": [], "confidence": 0.5})
    with pytest.raises(ValueError):
        parse_response(raw)


def test_parse_response_raises_on_invalid_json():
    with pytest.raises(ValueError):
        parse_response("this is not json")
