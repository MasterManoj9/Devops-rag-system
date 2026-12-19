from pathlib import Path
from tree_sitter import Language, Parser
import tree_sitter_python as tspython
import tree_sitter_javascript as tsjs
import tree_sitter_typescript as tsts

LANG_CONFIG = {
    ".py": (Language(tspython.language()), {"function_definition", "class_definition"}),
    ".js": (Language(tsjs.language()), {"function_declaration", "class_declaration", "method_definition"}),
    ".ts": (Language(tsts.language_typescript()), {"function_declaration", "class_declaration", "method_definition"}),
    ".tsx": (Language(tsts.language_tsx()), {"function_declaration", "class_declaration", "method_definition"}),
}

def _extract_name(node, source_bytes: bytes) -> str:
    name_node = node.child_by_field_name("name")
    if name_node is not None:
        return source_bytes[name_node.start_byte:name_node.end_byte].decode("utf-8", errors="ignore")
    return "anonymous"

def extract_multilang_chunks(file_path: Path, repo_root: Path, *, calls=None) -> list[dict]:
    cfg = LANG_CONFIG.get(file_path.suffix)
    if not cfg:
        return []

    language, target_types = cfg
    parser = Parser(language)
    source_bytes = file_path.read_bytes()
    tree = parser.parse(source_bytes)
    rel_path = file_path.relative_to(repo_root).as_posix()

    chunks = []
    stack = [tree.root_node]
    while stack:
        node = stack.pop()
        if calls is not None and node.type in {"call", "call_expression"}:
            fn = node.child_by_field_name("function")
            if fn is not None:
                name = fn.child_by_field_name("attribute") or fn.child_by_field_name("property") or fn
                if name.type in {"identifier", "property_identifier"}:
                    calls.append(((name.text or b'').decode("utf-8", errors="replace"), node.start_point[0] + 1))
        value = node.child_by_field_name("value")
        arrow = (node.type == "variable_declarator" and value is not None
                 and value.type in {"arrow_function", "function_expression"})
        if node.type in target_types or arrow:
            chunks.append({
                "file_path": rel_path,
                "symbol": _extract_name(node, source_bytes),
                "type": node.type,
                "start_line": node.start_point[0] + 1,
                "end_line": node.end_point[0] + 1,
                "code": source_bytes[node.start_byte:node.end_byte].decode("utf-8", errors="ignore"),
            })
        stack.extend(reversed(node.named_children))
    return chunks
