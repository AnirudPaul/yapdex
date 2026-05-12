"""Pin the default Ollama model. Changing this is a deliberate, plan-level decision."""
import importlib

import yapdex.constants


def test_default_ollama_model_is_qwen_coder_7b(monkeypatch):
    monkeypatch.delenv("YAPDEX_OLLAMA_MODEL", raising=False)
    importlib.reload(yapdex.constants)
    assert yapdex.constants.DEFAULT_OLLAMA_MODEL == "qwen2.5-coder:7b"


def test_default_ollama_url_unchanged(monkeypatch):
    """Regression: only the model changes."""
    monkeypatch.delenv("YAPDEX_OLLAMA_URL", raising=False)
    importlib.reload(yapdex.constants)
    assert yapdex.constants.DEFAULT_OLLAMA_URL == "http://localhost:11434"
