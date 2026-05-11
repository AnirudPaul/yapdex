"""Pydantic models for MCP tool input and output.

Every model is `frozen=True`-equivalent (pydantic v2 ConfigDict) — tool
results are immutable values that flow back to the AI client. Provenance is
embedded everywhere a symbol is referenced so callers can verify any claim.
"""
from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict

_FROZEN = ConfigDict(frozen=True)


class Provenance(BaseModel):
    model_config = _FROZEN
    file: str
    byte_start: int
    byte_end: int
    line_start: int
    line_end: int
    content_hash: str
    commit_hash: str


SymbolKind = Literal[
    "function", "method", "class", "async_function", "property", "module",
]


class SymbolRef(BaseModel):
    model_config = _FROZEN
    name: str
    qualified_name: str
    kind: SymbolKind
    signature: str | None
    is_public: bool
    resolution: Literal["full", "partial"]
    provenance: Provenance


class CallSite(BaseModel):
    model_config = _FROZEN
    caller: SymbolRef
    callee_name: str
    callee_qualified_name: str | None
    line: int
    byte_start: int
    byte_end: int


class SymbolDetail(BaseModel):
    model_config = _FROZEN
    symbol: SymbolRef
    level: Literal[1, 2, 3]
    summary: str | None  # populated when level>=2 AND L2 cache hit (Plan 04)
    source: str | None   # populated when level == 3


class RepoOverview(BaseModel):
    model_config = _FROZEN
    head_commit: str
    languages: dict[str, int]
    top_packages: list[str]
    entry_points: list[str]
    framework_signals: list[str]


class CursorUnknown(BaseModel):
    model_config = _FROZEN
    kind: Literal["cursor_unknown"] = "cursor_unknown"
    current_head: str
    reason: Literal["not_in_history", "older_than_horizon", "rebuilt"]
    fallback: RepoOverview


class SymbolRename(BaseModel):
    model_config = _FROZEN
    from_qualified_name: str
    to_qualified_name: str
    content_hash: str


class SignatureChange(BaseModel):
    model_config = _FROZEN
    qualified_name: str
    from_signature: str | None
    to_signature: str | None


class EdgeChange(BaseModel):
    model_config = _FROZEN
    caller_qualified_name: str
    callee_qualified_name: str


class ChangesDelta(BaseModel):
    model_config = _FROZEN
    kind: Literal["changes"] = "changes"
    from_commit: str
    to_commit: str

    # File-level (Plan-03 fallback path; also populated in rich path).
    added_files: list[str] = []
    modified_files: list[str] = []
    deleted_files: list[str] = []
    added_symbols: list[SymbolRef] = []

    # Rich structural delta (Plan-05 — populated when both endpoints are in
    # snapshots; empty lists in the file-level fallback path).
    removed_symbols: list[SymbolRef] = []
    renames: list[SymbolRename] = []
    signature_changes: list[SignatureChange] = []
    added_edges: list[EdgeChange] = []
    removed_edges: list[EdgeChange] = []
