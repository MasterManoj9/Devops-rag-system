import json
import pytest

from src.storage import db


@pytest.fixture(autouse=True)
def isolate_audit(tmp_path, monkeypatch):
    monkeypatch.setattr(db, "DB_PATH", tmp_path / "devops_rag.db")
    monkeypatch.delenv("PRIVATE_DASHBOARD", raising=False)
    for option in ("CHECKS","AGENTS","AUDIT","ARCHITECTURE"):
        monkeypatch.delenv("REVIEW_"+option, raising=False)
    monkeypatch.setenv("EXPORT_JSON", "1")
    monkeypatch.setenv("REVIEWER_TOKENS", json.dumps({
        "test-senior": {"name": "Example Reviewer", "role": "senior"},
        "test-standard": {"name": "Member", "role": "reviewer"}}))
    monkeypatch.setenv("REVIEWER_TOKEN", "test-senior")
    monkeypatch.setenv("REVIEWER_SIGNING_KEY", "x"*40)
    monkeypatch.setenv("GITHUB_WEBHOOK_SECRET", "test-hook")
