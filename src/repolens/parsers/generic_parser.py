"""Syntactic-only multi-language parser (Python is handled by python_parser)."""
from __future__ import annotations

import tree_sitter

from repolens.parsers.base import ParseResult, Symbol
from repolens.parsers.tree_sitter_setup import get_parser
from repolens.util.hashing import content_hash

# Per-language: list of (node_type, name_field, kind) tuples.
LANG_DEF_NODES: dict[str, list[tuple[str, str, str]]] = {
    "typescript": [
        ("function_declaration", "name", "function"),
        ("method_definition", "name", "method"),
        ("class_declaration", "name", "class"),
    ],
    "javascript": [
        ("function_declaration", "name", "function"),
        ("method_definition", "name", "method"),
        ("class_declaration", "name", "class"),
    ],
    "go": [
        ("function_declaration", "name", "function"),
        ("method_declaration", "name", "method"),
        ("type_declaration", "name", "class"),
    ],
    "rust": [
        ("function_item", "name", "function"),
        ("impl_item", "type", "class"),
        ("struct_item", "name", "class"),
    ],
    "java": [
        ("method_declaration", "name", "method"),
        ("class_declaration", "name", "class"),
    ],
}


# Same packaging-layout prefixes used by indexer.pipeline._module_dotted_for_python.
# Kept in sync manually; if a third prefix is needed, refactor into a shared util.
_PACKAGING_LAYOUT_PREFIXES: tuple[str, ...] = ("src", "lib")


def _module_dotted_for(path: str) -> str:
    no_ext = path.rsplit(".", 1)[0]
    parts = no_ext.replace("\\", "/").split("/")
    if parts and parts[0] in _PACKAGING_LAYOUT_PREFIXES:
        parts = parts[1:]
    return ".".join(parts)


def _walk(
    node: tree_sitter.Node,
    source: bytes,
    rules: list[tuple[str, str, str]],
    module_dotted: str,
    out: list[Symbol],
) -> None:
    for child in node.children:
        for node_type, name_field, kind in rules:
            if child.type == node_type:
                name_node = child.child_by_field_name(name_field)
                if name_node is None:
                    continue
                name = source[name_node.start_byte : name_node.end_byte].decode(
                    "utf-8", errors="replace"
                )
                body_text = source[child.start_byte : child.end_byte].decode(
                    "utf-8", errors="replace"
                )
                out.append(
                    Symbol(
                        name=name,
                        qualified_name=f"{module_dotted}.{name}",
                        kind=kind,
                        signature=None,
                        byte_start=child.start_byte,
                        byte_end=child.end_byte,
                        line_start=child.start_point[0] + 1,
                        line_end=child.end_point[0] + 1,
                        content_hash=content_hash(body_text),
                        is_public=True,
                    )
                )
                break
        # Always recurse — methods inside classes, etc.
        _walk(child, source, rules, module_dotted, out)


def parse_generic(path: str, source: bytes, *, language: str) -> ParseResult:
    rules = LANG_DEF_NODES.get(language)
    if rules is None:
        return ParseResult(path=path, language=language, error=f"no rules for {language}")
    parser = get_parser(language)
    try:
        tree = parser.parse(source)
    except Exception as e:
        return ParseResult(path=path, language=language, error=str(e))
    out: list[Symbol] = []
    _walk(tree.root_node, source, rules, _module_dotted_for(path), out)
    return ParseResult(path=path, language=language, symbols=out)
