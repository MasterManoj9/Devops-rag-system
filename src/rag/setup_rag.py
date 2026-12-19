import hashlib
import json
from pathlib import Path
import faiss
import numpy as np
from src.rag.embeddings import embedding_model

def build_and_save_index(chunks: list[dict], index_dir: str = "data/index",
                         retained: np.ndarray | None = None) -> None:
    """Retained vectors match the prefix of chunks, in the same order."""
    out_dir = Path(index_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    offset = len(retained) if retained is not None else 0
    texts = [f"File: {c['file_path']}\nSymbol: {c['symbol']}\n{c['code']}" for c in chunks[offset:]]
    vectors = retained
    if texts:
        fresh = np.asarray(embedding_model().encode(texts, normalize_embeddings=True,
                                                  batch_size=8), dtype="float32")
        vectors = fresh if retained is None or not offset else np.concatenate((retained, fresh))
    if vectors is None:
        vectors = np.empty((0, 768), dtype="float32")

    index = faiss.IndexFlatIP(vectors.shape[1])
    index.add(vectors)

    faiss.write_index(index, str(out_dir / "codebase.faiss"))
    (out_dir / "metadata.json").write_text(json.dumps(chunks, indent=2), encoding="utf-8")

def search_index(query: str, k: int = 5, index_dir: str = "data/index") -> list[dict]:
    out_dir = Path(index_dir)
    index = faiss.read_index(str(out_dir / "codebase.faiss"))
    metadata = json.loads((out_dir / "metadata.json").read_text(encoding="utf-8"))

    if not metadata:
        return []
    # Cache only vectors, never raw patches. Limit storage to the latest 256 queries.
    folder = out_dir / "queries"
    folder.mkdir(exist_ok=True)
    digest = hashlib.sha256(query.encode("utf-8")).hexdigest()
    path = folder / f"{digest}.npy"
    try:
        q_vec = np.load(path, allow_pickle=False)
        if q_vec.shape != (1, index.d) or q_vec.dtype != np.float32:
            raise ValueError("Invalid cached query")
    except (OSError, ValueError, EOFError):
        q_vec = np.asarray(embedding_model().encode([query], normalize_embeddings=True),
                           dtype="float32")
        np.save(path, q_vec, allow_pickle=False)
        files = sorted(folder.glob("*.npy"), key=lambda p: p.stat().st_mtime)
        for stale in files[:-256]:
            stale.unlink(missing_ok=True)
    scores, indices = index.search(q_vec, k)
    return [
        {**metadata[idx], "score": float(score)}
        for score, idx in zip(scores[0], indices[0])
        if idx != -1
    ]
