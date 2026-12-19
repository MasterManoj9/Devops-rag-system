"""SQLite is authoritative. Historical JSON is imported once and never trusted for identity."""
import json
import os
import sqlite3
from threading import Lock
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(os.getenv("REVIEW_DATA_DIR", "data"))
DB_PATH = ROOT / "devops_rag.db"


def now():
    return datetime.now(timezone.utc).isoformat()


@contextmanager
def connect():
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(DB_PATH, timeout=30)
    try:
        with conn:
            yield conn
    finally:
        conn.close()



_init_lock = Lock()


def init_db():
    with _init_lock:
        _initialize()


def _initialize():
    with connect() as c:
        c.execute("PRAGMA journal_mode=WAL")
        c.executescript("""
        CREATE TABLE IF NOT EXISTS approvals (
            id INTEGER PRIMARY KEY, pr_number INTEGER NOT NULL, repo TEXT,
            approved_by TEXT NOT NULL, role TEXT NOT NULL, identity_verified INTEGER NOT NULL,
            risk_level TEXT, impact_score REAL, approved_comments_json TEXT NOT NULL,
            published_url TEXT, created_at TEXT NOT NULL, draft_id TEXT, record TEXT NOT NULL
        );
        CREATE INDEX IF NOT EXISTS draft_lookup ON approvals(pr_number, draft_id);
        CREATE TABLE IF NOT EXISTS runs (
            id INTEGER PRIMARY KEY, repo TEXT, pr_number INTEGER, model TEXT,
            latency_sec REAL, reindexed_files INTEGER, total_comments INTEGER,
            approved_comments INTEGER, secret_hits INTEGER, created_at TEXT, record TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS migrations (name TEXT PRIMARY KEY);
        CREATE TABLE IF NOT EXISTS deliveries (id TEXT PRIMARY KEY, status TEXT, created_at TEXT);
        """)
        if c.execute("SELECT 1 FROM migrations WHERE name='legacy'").fetchone():
            return
        if not c.execute("INSERT OR IGNORE INTO migrations VALUES ('legacy')").rowcount:
            return
        root = DB_PATH.parent
        metrics = root / "metrics/runs.jsonl"
        if metrics.exists():
            with metrics.open(encoding="utf8") as stream:
                for line in stream:
                    try:
                        item = json.loads(line)
                    except ValueError:
                        continue
                    if isinstance(item, dict):
                        _run(c, item)
        for path in (root / "reviews").glob("pr_*_approved*.json"):
            try:
                data = json.loads(path.read_bytes())
                pr = int(path.name.split("_")[1])
            except (ValueError, IndexError):
                continue
            if isinstance(data, dict):
                data.update(pr_number=pr, identity_verified=False, role="legacy",
                            approved_by=data.get("approved_by") or data.get("senior_reviewer") or "unknown",
                            approved_at=data.get("approved_at") or datetime.fromtimestamp(
                                path.stat().st_mtime, timezone.utc).isoformat())
                _approval(c, data)


def _run(c, data):
    fields = ("repo", "pr_number", "model", "latency_sec", "reindexed_files",
              "total_comments", "approved_comments", "secret_hits", "timestamp")
    c.execute("INSERT INTO runs VALUES(NULL,?,?,?,?,?,?,?,?,?,?)",
              [data.get(k) for k in fields] + [json.dumps(data)])


def save_run(data):
    init_db()
    with connect() as c:
        _run(c, data)


def recent_runs():
    init_db()
    with connect() as c:
        rows = c.execute("SELECT record FROM runs ORDER BY id DESC LIMIT 25").fetchall()
        return [json.loads(r[0]) for r in reversed(rows)]


def _approval(c, data):
    impact = data.get("impact") or {}
    return c.execute("INSERT INTO approvals VALUES(NULL,?,?,?,?,?,?,?,?,?,?,?,?)", (
        data["pr_number"], data.get("repo"), data["approved_by"], data["role"],
        int(data["identity_verified"]), impact.get("risk_level"), impact.get("impact_score"),
        json.dumps(data.get("approved_comments", [])), data.get("published_url"),
        data["approved_at"], data.get("draft_id"), json.dumps(data))).lastrowid


def save_approval(data):
    init_db()
    with connect() as c:
        return _approval(c, data)


def approved(pr, digest):
    init_db()
    with connect() as c:
        return bool(c.execute("SELECT 1 FROM approvals WHERE pr_number=? AND draft_id=? "
                              "AND identity_verified=1", (pr, digest)).fetchone())


def mark_published(key, url):
    with connect() as c:
        c.execute("UPDATE approvals SET published_url=? WHERE id=?", (url, key))


def export_enabled():
    return os.getenv("EXPORT_JSON", "0") == "1"


def import_run(record):
    """Retrying a draft transfer must not create another pipeline run."""
    init_db()
    with connect() as conn:
        conn.execute("BEGIN IMMEDIATE")
        if not conn.execute("SELECT 1 FROM runs WHERE repo=? AND pr_number=? AND created_at=?",
                            (record["repo"], record["pr_number"], record["timestamp"])).fetchone():
            _run(conn, record)
