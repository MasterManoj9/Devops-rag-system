import json
import re
from pathlib import Path
from src.parsing.dependency_graph import get_impacted_callers
from src.rag.hybrid_search import hybrid_search

HUNK_RE = re.compile(r"^@@ -\d+(?:,\d+)? \+(\d+)(?:,(\d+))? @@", re.MULTILINE)

def extract_changed_lines(patch: str) -> set[int]:
    lines = set()
    position = None
    for line in (patch or "").splitlines():
        header = HUNK_RE.match(line)
        if header:
            position = int(header.group(1))
            if header.group(2) == "0":
                position += 1
        elif position is not None:
            if line.startswith(("+", "-")):
                lines.add(position)
            if line.startswith((" ", "+")):
                position += 1
    return lines

def build_pr_context(pr_files: list[dict], index_dir: str = "data/index") -> list[dict]:
    metadata = json.loads((Path(index_dir) / "metadata.json").read_text(encoding="utf-8"))
    contexts = []

    for f in pr_files:
        fname = f["filename"]
        changed_lines = extract_changed_lines(f.get("patch", ""))
        touched_symbols = [
            m for m in metadata
            if m["file_path"].replace("\\", "/") == fname
            and any(m["start_line"] <= ln <= m["end_line"] for ln in changed_lines)
        ]

        impacts = [get_impacted_callers(s["symbol"], index_dir) for s in touched_symbols]
        rag_hits = hybrid_search(f.get("patch") or fname, k=4, index_dir=index_dir)
        test_hits = [
            h for h in hybrid_search(f"test {fname} " + " ".join(s["symbol"] for s in touched_symbols), k=6, index_dir=index_dir)
            if "test" in h["file_path"].lower()
        ][:3]

        contexts.append({
            "filename": fname,
            "patch": f.get("patch", ""),
            "touched_symbols": [s["symbol"] for s in touched_symbols],
            "impact_analysis": impacts,
            "related_code": rag_hits,
            "related_tests": test_hits,
        })
    return contexts
