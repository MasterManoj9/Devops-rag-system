"""Fixed Flask retrieval benchmark. Run after indexing pallets/flask."""
import json
from pathlib import Path


# Query, expected symbol, file relative to src/flask.
GOLDEN_SET = [
    ("update_template_context", "update_template_context", "app.py"),
    ("process HTTP response object before returning", "process_response", "app.py"),
    ("register blueprint on Flask application", "register_blueprint", "sansio/app.py"),
    ("dispatch incoming request to view function", "full_dispatch_request", "app.py"),
    ("create_jinja_environment", "create_jinja_environment", "app.py"),
    ("handle_url_build_error", "handle_url_build_error", "sansio/app.py"),
    ("open_session", "open_session", "sessions.py"),
    ("save_session", "save_session", "sessions.py"),
    ("test_request_context", "test_request_context", "app.py"),
    ("create_url_adapter", "create_url_adapter", "app.py"),
    ("send a static file from the application static folder", "send_static_file", "app.py"),
    ("convert a view return value to a response", "make_response", "app.py"),
    ("build URL for endpoint with values", "url_for", "app.py"),
    ("register a function to run before each request", "before_request", "sansio/scaffold.py"),
    ("SEND_FILE_MAX_AGE_DEFAULT cache timeout", "get_send_file_max_age", "app.py"),
]


def evaluate(retriever, k=5, cases=GOLDEN_SET):
    hits = 0
    reciprocal = 0.0
    for query, symbol, file in cases:
        for rank, row in enumerate(retriever(query, k=k)[:k], 1):
            if row["symbol"] == symbol and row["file_path"] == "src/flask/" + file:
                hits += 1
                reciprocal += 1 / rank
                break
    return {"hit_at_k": round(hits / len(cases), 3),
            "mrr": round(reciprocal / len(cases), 3)}


# Frozen before scoring. No targets from the development set.
HOLDOUT_SET = [
    ("load configuration from a Python file", "from_pyfile", "config.py"),
    ("from_prefixed_env", "from_prefixed_env", "config.py"),
    ("return a JSON response for a view", "jsonify", "json/__init__.py"),
    ("stream_with_context", "stream_with_context", "helpers.py"),
    ("store a message for the next request", "flash", "helpers.py"),
    ("get_flashed_messages", "get_flashed_messages", "helpers.py"),
    ("run teardown callbacks at the end of a request", "do_teardown_request", "app.py"),
    ("handle_user_exception", "handle_user_exception", "app.py"),
    ("create a test client for this application", "test_client", "app.py"),
    ("get_cookie_domain", "get_cookie_domain", "sessions.py"),
]


if __name__ == "__main__":
    from src.rag.setup_rag import search_index
    from src.rag.hybrid_search import hybrid_search
    rows = json.loads(Path("data/index/metadata.json").read_text(encoding="utf-8"))
    targets = {(r["symbol"], r["file_path"]) for r in rows}
    report: dict[str, object] = {"k": 5}
    for name, cases in (("development", GOLDEN_SET), ("holdout", HOLDOUT_SET)):
        missing = [s for _, s, f in cases if (s, "src/flask/" + f) not in targets]
        if missing:
            raise SystemExit(f"Index pallets/flask first. Missing targets: {missing}")
        report[name] = {"queries": len(cases),
                        "dense_only": evaluate(search_index, cases=cases),
                        "hybrid_bm25_faiss": evaluate(hybrid_search, cases=cases)}
    print(json.dumps(report, indent=2))
