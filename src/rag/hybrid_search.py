import json
import re
from functools import lru_cache
from pathlib import Path
from rank_bm25 import BM25Okapi
from src.rag.setup_rag import search_index

TOKEN_RE = re.compile(r"[A-Za-z_][A-Za-z0-9_]*|[0-9]+")

def _tokenize(text: str) -> list[str]:
    tokens = []
    for token in TOKEN_RE.findall(text.lower()):
        if token not in {"a", "an", "the", "to", "from", "on", "for", "in", "with"}:
            tokens.append(token)
    return tokens

@lru_cache(maxsize=2)
def _corpus(path, modified_ns, size):
    rows = json.loads(path.read_text(encoding="utf-8"))
    tokens = [
        _tokenize(f"{m['file_path']} {m['symbol']} {m['code']}")
        + 3 * _tokenize(m["symbol"].replace("_", " "))
        for m in rows
    ]
    return rows, BM25Okapi(tokens) if any(tokens) else None


def _key(row):
    return row["file_path"], row["symbol"], row["start_line"]


def hybrid_search(
    query: str,
    k: int = 5,
    candidates: int = 20,
    rrf_k: int = 60,
    index_dir: str = "data/index",
) -> list[dict]:
    if k <= 0 or candidates <= 0:
        return []
    if rrf_k < 0:
        raise ValueError("rrf_k must be nonnegative")
    path = (Path(index_dir) / "metadata.json").resolve()
    stat = path.stat()
    rows, bm25 = _corpus(path, stat.st_mtime_ns, stat.st_size)
    if not rows:
        return []
    dense = search_index(query, k=min(candidates, len(rows)), index_dir=index_dir)
    identifier = query.strip().casefold()
    exact = [row for row in rows if row["symbol"].casefold() == identifier]
    sparse = []
    if bm25 is not None:
        scores = bm25.get_scores(_tokenize(query))
        # Unmatched documents must not receive a lexical vote.
        matches = (i for i, score in enumerate(scores) if score > 0)
        ranked = sorted(matches, key=lambda i: -scores[i])
        sparse = [rows[i] for i in ranked[:candidates]]

    items = {}
    fused: dict[tuple, float] = {}
    for ranking in (dense, sparse):
        seen = set()
        for rank, row in enumerate(ranking, 1):
            key = _key(row)
            if key not in seen:
                seen.add(key)
                items[key] = row
                fused[key] = fused.get(key, 0.0) + 1 / (rrf_k + rank)
    # An exact definition is stronger evidence than a reference in a short body.
    # Preserve semantic order among definitions with the same name.
    if exact:
        dense_order = {_key(row): i for i, row in enumerate(dense)}
        for row in exact:
            key = _key(row)
            items[key] = row
            fused.setdefault(key, 0.0)
        order = sorted(fused, key=lambda key: (
            key[1].casefold() != identifier,
            dense_order.get(key, len(dense)) if key[1].casefold() == identifier else 0,
            -fused[key]))
    else:
        order = sorted(fused, key=fused.__getitem__, reverse=True)
    return [{**items[key], "rrf_score": round(fused[key], 5)}
            for key in order[:k]]
