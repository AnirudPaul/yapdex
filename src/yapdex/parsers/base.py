"""Parser-output dataclasses shared across language backends."""
from __future__ import annotations

from dataclasses import dataclass, field


@dataclass(frozen=True)
class Symbol:
    name: str
    qualified_name: str
    kind: str  # function | class | method | async_function | property | module
    signature: str | None
    byte_start: int
    byte_end: int
    line_start: int
    line_end: int
    content_hash: str
    is_public: bool


@dataclass(frozen=True)
class CallEdge:
    """A call originating inside `caller_qname`. callee_qname may be None if unresolved."""
    caller_qname: str
    callee_name: str
    callee_qname: str | None
    byte_start: int
    byte_end: int


@dataclass(frozen=True)
class ImportEdge:
    module: str
    imported_name: str | None
    alias: str | None


@dataclass(frozen=True)
class ParseResult:
    path: str  # repo-relative posix path
    language: str
    symbols: list[Symbol] = field(default_factory=list)
    calls: list[CallEdge] = field(default_factory=list)
    imports: list[ImportEdge] = field(default_factory=list)
    error: str | None = None
