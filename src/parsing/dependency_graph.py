import ast
import json
from collections import defaultdict
from pathlib import Path

def _get_call_name(node: ast.Call) -> str | None:
    if isinstance(node.func, ast.Name):
        return node.func.id
    if isinstance(node.func, ast.Attribute):
        return node.func.attr
    return None

def build_call_graph(repo_root: Path, out_dir: str = "data/index") -> dict:
    callers = defaultdict(list)

    for py_file in repo_root.rglob("*.py"):
        if py_file.is_symlink():
            continue
        rel_path = py_file.relative_to(repo_root).as_posix()
        source = py_file.read_text(encoding="utf-8", errors="ignore")
        try:
            tree = ast.parse(source)
        except SyntaxError:
            continue

        for node in ast.walk(tree):
            if isinstance(node, ast.Call):
                name = _get_call_name(node)
                if name:
                    callers[name].append({"file_path": rel_path, "line": node.lineno})

    graph_path = Path(out_dir) / "call_graph.json"
    graph_path.parent.mkdir(parents=True, exist_ok=True)
    graph_path.write_text(json.dumps(callers, indent=2), encoding="utf-8")
    return dict(callers)

def get_impacted_callers(symbol: str, out_dir: str = "data/index") -> dict:
    graph = json.loads((Path(out_dir) / "call_graph.json").read_text(encoding="utf-8"))
    hits = graph.get(symbol, [])
    unique_files = sorted({h["file_path"] for h in hits})
    return {
        "symbol": symbol,
        "total_calls": len(hits),
        "dependent_files": unique_files,
        "sample_locations": hits[:10],
    }
