"""Stable content hashing for source-text fragments."""
from __future__ import annotations

import hashlib
import re
import unicodedata

_BLANK_RUN = re.compile(r"\n{2,}")


def _normalize(source: str) -> str:
    source = unicodedata.normalize("NFC", source)
    lines = [line.rstrip() for line in source.splitlines()]
    joined = "\n".join(lines)
    joined = _BLANK_RUN.sub("\n\n", joined)
    return joined.rstrip("\n")


def content_hash(source: str) -> str:
    """Return a 64-char hex sha256 of `source` with whitespace normalized."""
    return hashlib.sha256(_normalize(source).encode("utf-8")).hexdigest()
