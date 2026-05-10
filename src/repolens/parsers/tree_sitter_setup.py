"""Lazy tree-sitter parser construction."""
from __future__ import annotations

from functools import cache

import tree_sitter
from tree_sitter_language_pack import get_language

# Maps the walker's language strings to tree-sitter-language-pack names.
TS_LANG_NAMES: dict[str, str] = {
    "python": "python",
    "typescript": "typescript",
    "javascript": "javascript",
    "go": "go",
    "rust": "rust",
    "java": "java",
}


@cache
def get_parser(language: str) -> tree_sitter.Parser:
    """Return a cached tree_sitter.Parser configured for `language`."""
    if language not in TS_LANG_NAMES:
        raise ValueError(f"unsupported language: {language}")
    lang = get_language(TS_LANG_NAMES[language])
    try:
        parser = tree_sitter.Parser(lang)
    except TypeError:
        parser = tree_sitter.Parser()
        parser.language = lang
    return parser
