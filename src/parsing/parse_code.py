import ast
from pathlib import Path

def extract_code_chunks(file_path: Path, repo_root: Path) -> list[dict]:
    source = file_path.read_text(encoding="utf-8", errors="ignore")
    try:
        tree = ast.parse(source)
    except SyntaxError:
        return []
    rel_path = file_path.relative_to(repo_root).as_posix()
    chunks = []

    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            segment = ast.get_source_segment(source, node)
            if segment:
                chunks.append({
                    "file_path": rel_path,
                    "symbol": node.name,
                    "type": type(node).__name__,
                    "start_line": node.lineno,
                    "end_line": node.end_lineno,
                    "code": segment,
                })
    return chunks
