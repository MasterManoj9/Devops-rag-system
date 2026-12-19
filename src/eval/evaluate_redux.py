"""Run from the project root after cloning reduxjs/redux into data/repos/reduxjs__redux."""
import json
from pathlib import Path
from time import perf_counter

CASES = [
    ("createStore", "createStore", "createStore"),
    ("read the current store state", "getState", "createStore"),
    ("subscribe a listener to store changes", "subscribe", "createStore"),
    ("dispatch", "dispatch", "createStore"),
    ("replaceReducer", "replaceReducer", "createStore"),
    ("compose functions from right to left", "compose", "compose"),
    ("applyMiddleware", "applyMiddleware", "applyMiddleware"),
    ("combine several slice reducers into a root reducer", "combineReducers", "combineReducers"),
    ("bindActionCreators", "bindActionCreators", "bindActionCreators"),
    ("check whether a value is a plain object", "isPlainObject", "utils/isPlainObject"),
]


if __name__ == "__main__":
    from src.parsing.treesitter_parser import extract_multilang_chunks
    from src.rag.incremental_index import sync_incremental_index
    from src.rag.hybrid_search import hybrid_search
    from src.rag.setup_rag import search_index

    root = Path("data/repos/reduxjs__redux")
    out = Path("data/index-redux")
    if not root.is_dir():
        raise SystemExit("Clone reduxjs/redux first")
    report: dict[str, dict] = {}
    for label in ("first", "repeat"):
        start = perf_counter()
        changed, count = sync_incremental_index(root, extract_multilang_chunks, index_dir=out)
        report[label] = dict(seconds=round(perf_counter()-start, 5), changed=changed, symbols=count)
    rows = json.loads((out/"metadata.json").read_text(encoding="utf-8"))
    targets = {(r["file_path"], r["symbol"]) for r in rows}
    for method in (search_index, hybrid_search):
        ranks = []
        for query, symbol, file in CASES:
            target = (f"src/{file}.ts", symbol)
            if target not in targets:
                raise ValueError(target)
            hits = method(query, k=5, index_dir=str(out))
            ranks.append(next((i for i, r in enumerate(hits, 1)
                               if (r["file_path"], r["symbol"]) == target), 0))
        report[method.__name__] = dict(ranks=ranks, hit_at_5=sum(bool(i) for i in ranks)/len(ranks),
                                      mrr=round(sum(1/i for i in ranks if i)/len(ranks), 3))
    print(json.dumps(report))
