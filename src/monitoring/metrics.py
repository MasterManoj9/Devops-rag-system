import json
from src.storage import db
from datetime import datetime, timezone
from pathlib import Path

LOG_PATH = Path("data/metrics/runs.jsonl")

def log_review_run(
    repo: str,
    pr_number: int,
    model: str,
    latency_sec: float,
    changed_files_reindexed: int,
    total_comments: int,
    approved_comments: int | None,
    secret_hits: int,
    provider: str = "ollama",
    status: str = "reviewed",
) -> None:
    record = {
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "repo": repo,
        "pr_number": pr_number,
        "model": model,
        "provider": provider,
        "status": status,
        "latency_sec": round(latency_sec, 2),
        "reindexed_files": changed_files_reindexed,
        "total_comments": total_comments,
        "approved_comments": approved_comments,
        "approval_rate": None if approved_comments is None else round(approved_comments / total_comments, 2) if total_comments else 0.0,
        "secret_hits": secret_hits,
    }
    db.save_run(record)
    if not db.export_enabled():
        return
    LOG_PATH.parent.mkdir(parents=True, exist_ok=True)
    with LOG_PATH.open("a", encoding="utf-8") as f:
        f.write(json.dumps(record) + "\n")
