"""Project-wide closed enums and default config values.

ROLE_TAGS is the source of truth for `compositional`'s role_tags filter and
the L2 cache's `role_tags` column. Adding a tag is a deliberate change that
requires updating the LLM prompt and any place that tests for specific tags.
"""
from __future__ import annotations

import os

ROLE_TAGS: frozenset[str] = frozenset({
    "auth", "authz",
    "validator", "parser", "serializer", "formatter",
    "http_handler", "route_handler", "middleware", "cli_command",
    "db_read", "db_write", "cache",
    "queue_producer", "queue_consumer", "scheduler", "worker",
    "file_io", "network_io",
    "crypto",
    "config", "factory", "builder",
    "error_handler", "logger",
    "fixture", "test_helper",
    "migration", "entry_point",
    "internal_util",
})

SIDE_EFFECTS: frozenset[str] = frozenset({
    "db_read", "db_write",
    "network_io", "file_io",
    "subprocess", "stdout", "stderr",
    "global_state",
})

DEFAULT_OLLAMA_URL: str = os.environ.get("REPOLENS_OLLAMA_URL", "http://localhost:11434")
DEFAULT_OLLAMA_MODEL: str = os.environ.get("REPOLENS_OLLAMA_MODEL", "qwen2.5-coder:7b")
