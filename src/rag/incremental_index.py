import hashlib
import json
from pathlib import Path

import faiss
import numpy as np

from src.parsing.treesitter_parser import extract_multilang_chunks
from src.rag.setup_rag import build_and_save_index


def file_sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def sync_incremental_index(repo_root: Path, parse_fn,
                           extensions=(".py", ".js", ".ts", ".tsx"),
                           index_dir="data/index") -> tuple[int, int]:
    out = Path(index_dir)
    out.mkdir(parents=True, exist_ok=True)
    manifest = out / "file_hashes.json"
    current = {
        p.relative_to(repo_root).as_posix(): file_sha256(p)
        for p in sorted(repo_root.rglob("*"))
        if p.suffix in extensions and not p.is_symlink() and p.is_file()
        and ".git" not in p.parts
    }
    graph_path = out / "call_graph.json"
    try:
        graph = json.loads(graph_path.read_text(encoding="utf-8"))
        old = json.loads(manifest.read_text(encoding="utf-8"))
        chunks = json.loads((out / "metadata.json").read_text(encoding="utf-8"))
        index = faiss.read_index(str(out / "codebase.faiss"))
        if index.ntotal != len(chunks) or not isinstance(old, dict):
            raise ValueError("Incomplete index")
    except (OSError, RuntimeError, ValueError):
        old, chunks, index, graph = {}, [], None, {}

    changed = [name for name, digest in current.items() if old.get(name) != digest]
    deleted = old.keys() - current.keys()
    if index is not None and not changed and not deleted:
        print("Index up to date \u2014 0 files changed.")
        return 0, len(chunks)

    discard = deleted.union(changed)
    keep = [i for i, chunk in enumerate(chunks) if chunk["file_path"] not in discard]
    retained = index.reconstruct_batch(np.asarray(keep, dtype="int64")) if keep else None
    merged = [chunks[i] for i in keep]
    for symbol in list(graph):
        hits = [hit for hit in graph[symbol] if hit["file_path"] not in discard]
        if hits:
            graph[symbol] = hits
        else:
            del graph[symbol]
    for name in changed:
        calls: list[tuple[str, int]] = []
        kwargs = {"calls": calls} if parse_fn is extract_multilang_chunks else {}
        merged.extend(parse_fn(repo_root / name, repo_root, **kwargs))
        for symbol, line in calls:
            graph.setdefault(symbol, []).append({"file_path": name, "line": line})

    # Invalidate first so a failed write triggers a full rebuild on retry.
    manifest.unlink(missing_ok=True)
    build_and_save_index(merged, index_dir=index_dir, retained=retained)
    graph_path.write_text(json.dumps(graph), encoding="utf-8")
    manifest.write_text(json.dumps(current, indent=2), encoding="utf-8")
    print(f"Incremental sync: re-parsed {len(changed)} files, deleted {len(deleted)}, "
          f"total chunks {len(merged)}")
    return len(changed), len(merged)
