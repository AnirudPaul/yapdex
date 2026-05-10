"""Python symbol extraction via tree-sitter (no semantics — that's the resolver)."""
from __future__ import annotations

import tree_sitter

from repolens.parsers.base import ImportEdge, ParseResult, Symbol
from repolens.parsers.tree_sitter_setup import get_parser
from repolens.util.hashing import content_hash


def _is_public(name: str) -> bool:
    if name.startswith("__") and name.endswith("__"):
        return True
    return not name.startswith("_")


def _signature(node: tree_sitter.Node, source: bytes) -> str:
    """Return the def/class line up to the colon, source-extracted."""
    src = source[node.start_byte: node.end_byte]
    depth = 0
    for i, b in enumerate(src):
        c = bytes([b])
        if c == b"(":
            depth += 1
        elif c == b")":
            depth -= 1
        elif c == b":" and depth == 0:
            return src[:i].decode("utf-8", errors="replace").strip()
    return src.decode("utf-8", errors="replace").splitlines()[0].strip()


def _node_text(node: tree_sitter.Node, source: bytes) -> str:
    return source[node.start_byte: node.end_byte].decode("utf-8", errors="replace")


def _make_symbol(
    *,
    node: tree_sitter.Node,
    name: str,
    qualified_name: str,
    kind: str,
    source: bytes,
    is_public: bool,
) -> Symbol:
    body_text = _node_text(node, source)
    return Symbol(
        name=name,
        qualified_name=qualified_name,
        kind=kind,
        signature=_signature(node, source),
        byte_start=node.start_byte,
        byte_end=node.end_byte,
        line_start=node.start_point[0] + 1,
        line_end=node.end_point[0] + 1,
        content_hash=content_hash(body_text),
        is_public=is_public,
    )


def _identifier_name(parent: tree_sitter.Node) -> str | None:
    for child in parent.children:
        if child.type == "identifier":
            return child.text.decode("utf-8", errors="replace")
    return None


def _decorated_target(decorated: tree_sitter.Node) -> tree_sitter.Node | None:
    for c in decorated.children:
        if c.type in ("function_definition", "class_definition"):
            return c
    return None


def _is_async(func_node: tree_sitter.Node) -> bool:
    for c in func_node.children:
        if c.type == "async":
            return True
    return False


def _walk_class(
    class_node: tree_sitter.Node,
    source: bytes,
    module_dotted: str,
    class_name: str,
    container_public: bool,
) -> list[Symbol]:
    symbols: list[Symbol] = []
    body = next((c for c in class_node.children if c.type == "block"), None)
    if body is None:
        return symbols
    for child in body.children:
        target = None
        if child.type == "function_definition":
            target = child
        elif child.type == "decorated_definition":
            target = _decorated_target(child)
        if target is None or target.type != "function_definition":
            continue
        name = _identifier_name(target)
        if name is None:
            continue
        kind = "async_function" if _is_async(target) else "method"
        public = container_public and _is_public(name)
        symbols.append(_make_symbol(
            node=target, name=name,
            qualified_name=f"{module_dotted}.{class_name}.{name}",
            kind=kind, source=source, is_public=public,
        ))
    return symbols


def _parse_import_statement(node: tree_sitter.Node, source: bytes) -> list[ImportEdge]:
    edges: list[ImportEdge] = []
    for c in node.children:
        if c.type == "dotted_name":
            edges.append(ImportEdge(module=_node_text(c, source), imported_name=None, alias=None))
        elif c.type == "aliased_import":
            module = None
            alias = None
            for cc in c.children:
                if cc.type == "dotted_name":
                    module = _node_text(cc, source)
                elif cc.type == "identifier":
                    alias = _node_text(cc, source)
            if module:
                edges.append(ImportEdge(module=module, imported_name=None, alias=alias))
    return edges


def _parse_from_import(node: tree_sitter.Node, source: bytes) -> list[ImportEdge]:
    edges: list[ImportEdge] = []
    module: str | None = None
    saw_module = False
    for c in node.children:
        if not saw_module and c.type in ("dotted_name", "relative_import"):
            module = _node_text(c, source)
            saw_module = True
            continue
        if c.type == "dotted_name" and saw_module:
            edges.append(ImportEdge(module=module or "", imported_name=_node_text(c, source), alias=None))
        elif c.type == "aliased_import" and saw_module:
            imported = None
            alias = None
            for cc in c.children:
                if cc.type == "dotted_name":
                    imported = _node_text(cc, source)
                elif cc.type == "identifier":
                    alias = _node_text(cc, source)
            if imported:
                edges.append(ImportEdge(module=module or "", imported_name=imported, alias=alias))
    return edges


def _walk_module(
    root: tree_sitter.Node,
    source: bytes,
    module_dotted: str,
    container_public: bool,
) -> tuple[list[Symbol], list[ImportEdge]]:
    symbols: list[Symbol] = []
    imports: list[ImportEdge] = []
    for child in root.children:
        if child.type in ("function_definition", "decorated_definition"):
            target = child if child.type == "function_definition" else _decorated_target(child)
            if target is None:
                continue
            if target.type == "class_definition":
                class_name = _identifier_name(target)
                if class_name is None:
                    continue
                class_public = container_public and _is_public(class_name)
                symbols.append(_make_symbol(
                    node=target, name=class_name,
                    qualified_name=f"{module_dotted}.{class_name}",
                    kind="class", source=source, is_public=class_public,
                ))
                symbols.extend(_walk_class(target, source, module_dotted, class_name, class_public))
                continue
            name = _identifier_name(target)
            if name is None:
                continue
            kind = "async_function" if _is_async(target) else "function"
            public = container_public and _is_public(name)
            symbols.append(_make_symbol(
                node=target, name=name,
                qualified_name=f"{module_dotted}.{name}",
                kind=kind, source=source, is_public=public,
            ))
        elif child.type == "class_definition":
            name = _identifier_name(child)
            if name is None:
                continue
            class_public = container_public and _is_public(name)
            symbols.append(_make_symbol(
                node=child, name=name,
                qualified_name=f"{module_dotted}.{name}",
                kind="class", source=source, is_public=class_public,
            ))
            symbols.extend(_walk_class(child, source, module_dotted, name, class_public))
        elif child.type == "import_statement":
            imports.extend(_parse_import_statement(child, source))
        elif child.type == "import_from_statement":
            imports.extend(_parse_from_import(child, source))
    return symbols, imports


def parse_python(path: str, source: bytes, *, module_dotted: str) -> ParseResult:
    """Parse Python `source` and return symbols + imports for `path`."""
    parser = get_parser("python")
    try:
        tree = parser.parse(source)
    except Exception as e:
        return ParseResult(path=path, language="python", error=str(e))

    symbols, imports = _walk_module(tree.root_node, source, module_dotted, container_public=True)
    return ParseResult(path=path, language="python", symbols=symbols, imports=imports)
