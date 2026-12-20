"""Verify signed GitHub deliveries and queue draft-only pull request analysis."""
import hashlib
import hmac
import json
import logging
import os
import re
from threading import Lock

from fastapi import APIRouter, BackgroundTasks, Header, HTTPException, Request
from src.storage import db

router = APIRouter()
pipeline_lock = Lock()


def verify_github_signature(body, signature):
    secret = os.getenv("GITHUB_WEBHOOK_SECRET")
    if not secret or not signature:
        return False
    expected = "sha256=" + hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected.encode(), signature.encode())


def analyze(repo, number, delivery):
    status = "failed"
    try:
        from src.main import run_pipeline_ci
        with pipeline_lock:
            run_pipeline_ci(repo, number)
        status = "completed"
    except Exception:
        logging.exception("Analysis failed for %s #%s", repo, number)
    finally:
        with db.connect() as conn:
            conn.execute("UPDATE deliveries SET status=? WHERE id=?", (status, delivery))


@router.post("/api/webhooks/github")
async def github_webhook(request: Request, background_tasks: BackgroundTasks,
                         x_github_event: str | None = Header(None),
                         x_hub_signature_256: str | None = Header(None)):
    body = await request.body()
    if not verify_github_signature(body, x_hub_signature_256):
        raise HTTPException(401, "Invalid webhook signature")
    if x_github_event != "pull_request":
        return {"ignored": x_github_event}
    try:
        data = json.loads(body)
        action = data["action"]
        if action not in ("opened", "synchronize", "reopened"):
            return {"ignored_action": action}
        repo = data["repository"]["full_name"]
        number = data["pull_request"]["number"]
        if (not re.fullmatch(r"[A-Za-z0-9-]+/[A-Za-z0-9_][A-Za-z0-9_.-]*", repo)
                or type(number) is not int or number <= 0):
            raise ValueError()
    except (KeyError, TypeError, ValueError):
        raise HTTPException(400, "Invalid pull request payload")
    if os.getenv("WEB_ONLY") == "1":
        raise HTTPException(503,"Send webhook to the analysis worker")
    delivery = hashlib.sha256(body).hexdigest()
    db.init_db()
    with db.connect() as conn:
        inserted = conn.execute("""INSERT INTO deliveries VALUES(?, 'queued', ?)
            ON CONFLICT(id) DO UPDATE SET status='queued',created_at=excluded.created_at
            WHERE deliveries.status='failed' """, (delivery, db.now())).rowcount
    if inserted:
        background_tasks.add_task(analyze, repo, number, delivery)
    return {"status": "queued" if inserted else "duplicate", "repo": repo, "pr_number": number}
