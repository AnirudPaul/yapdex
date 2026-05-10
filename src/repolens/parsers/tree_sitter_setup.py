"""Lazy tree-sitter parser construction (one parser per language, cached)."""
from __future__ import annotations

from collections.abc import Callable
from functools import cache

import tree_sitter
import tree_sitter_go
import tree_sitter_java
import tree_sitter_javascript
import tree_sitter_python
import tree_sitter_rust
import tree_sitter_typescript

# Each entry returns the raw language pointer for that grammar.
_LANGUAGE_FACTORIES: dict[str, Callable[[], object]] = {
    "python": tree_sitter_python.language,
    "javascript": tree_sitter_javascript.language,
    "typescript": tree_sitter_typescript.language_typescript,
    "go": tree_sitter_go.language,
    "rust": tree_sitter_rust.language,
    "java": tree_sitter_java.language,
}


@cache
def get_parser(language: str) -> tree_sitter.Parser:
    """Return a cached `tree_sitter.Parser` configured for `language`."""
    factory = _LANGUAGE_FACTORIES.get(language)
    if factory is None:
        raise ValueError(f"unsupported language: {language}")
    lang = tree_sitter.Language(factory())
    return tree_sitter.Parser(lang)
