"""Serve the local review queue and persist verified approval decisions."""
import hashlib
import json
import os
import re
import secrets
from src.api.auth import require_reviewer, require_senior
from src.storage import db
from src.api.webhook import router
from datetime import datetime, timezone
from pathlib import Path
from tempfile import NamedTemporaryFile
from threading import Lock

import requests
from fastapi import FastAPI, Depends, Header, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field, StrictInt

from src.integrations.github_publisher import publish_pr_review

ROOT = Path(os.getenv("REVIEW_DATA_DIR", "data"))
REVIEWS_DIR = ROOT / "reviews"
METRICS_PATH = ROOT / "metrics/runs.jsonl"
STATIC_DIR = Path(__file__).parent / "static"
app = FastAPI(title="DevOps RAG Approval Queue")
app.include_router(router)
app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")
lock = Lock()


@app.middleware("http")
async def browser_guard(request: Request, call_next):
    if (request.method in ("GET", "HEAD") and request.url.path.startswith("/api/")
            and os.getenv("PRIVATE_DASHBOARD") == "1"):
        try:
            require_reviewer(request.headers.get("authorization"))
        except HTTPException as exc:
            return JSONResponse({"detail": exc.detail}, exc.status_code)
    if request.method == "POST":
        origin = request.headers.get("origin")
        if origin and origin != str(request.base_url).rstrip("/"):
            return JSONResponse({"detail": "Cross-origin write rejected"}, 403)
        if request.headers.get("content-type", "").split(";")[0] != "application/json":
            return JSONResponse({"detail": "Expected JSON"}, 415)
    response = await call_next(request)
    response.headers["Cache-Control"] = "no-store"
    response.headers["X-Frame-Options"] = "DENY"
    return response


class ApprovalPayload(BaseModel):
    approved_indices: list[StrictInt] = Field(default_factory=list)
    draft_id: str | None = None
    repo: str | None = None
    publish: bool = False


@app.get("/")
def serve_ui():
    return FileResponse(STATIC_DIR / "index.html")


def approved_path(pr):
    return REVIEWS_DIR / f"pr_{pr}_approved.json"


@app.get("/api/reviews/{pr_number}")
def get_review(pr_number: int):
    path = REVIEWS_DIR / f"pr_{pr_number}_draft.json"
    try:
        raw = path.read_bytes()
        data = json.loads(raw)
    except FileNotFoundError:
        raise HTTPException(404, "Draft not found")
    except ValueError:
        raise HTTPException(422, "Invalid draft JSON")
    if (not isinstance(data, dict) or not isinstance(data.get("impact", {}), dict)
            or not isinstance(data.get("comments", []), list)
            or not all(isinstance(c, dict) for c in data.get("comments", []))):
        raise HTTPException(422, "Invalid draft format")
    data["draft_id"] = hashlib.sha256(raw).hexdigest()
    data["pr_number"] = pr_number
    return data


def senior_required(impact):
    return bool(impact.get("require_manual_approval") or impact.get("risk_level") in ("HIGH", "CRITICAL"))


@app.get("/api/reviews")
def list_reviews():
    items = []
    for path in sorted(REVIEWS_DIR.glob("pr_*_draft.json"), key=lambda p: p.stat().st_mtime, reverse=True):
        match = re.fullmatch(r"pr_(\d+)_draft.json", path.name)
        if not match:
            continue
        pr = int(match[1])
        try:
            data = get_review(pr)
        except HTTPException:
            items.append({"pr_number": pr, "error": "Unreadable draft"})
            continue
        impact = data.get("impact", {})
        saved = approved_path(pr)
        current = db.approved(pr, data["draft_id"])
        items.append(dict(pr_number=pr, repo=data.get("repo"), summary=data.get("summary", ""),
                          risk_level=impact.get("risk_level", "UNKNOWN"),
                          impact_score=impact.get("impact_score", 0),
                          require_manual_approval=senior_required(impact),
                          comment_count=len(data.get("comments", [])),
                          has_approved_file=saved.exists(), approved=current))
    return items


@app.post("/api/reviews/{pr_number}/approve")
def approve_review(pr_number: int, payload: ApprovalPayload, user: dict = Depends(require_reviewer),
                   x_publish_token: str = Header("")):
    with lock:
        draft = get_review(pr_number)
        if payload.draft_id and payload.draft_id != draft["draft_id"]:
            raise HTTPException(409, "Draft changed. Refresh before signing.")
        name = user["name"]
        indices = payload.approved_indices
        comments = draft.get("comments", [])
        if len(set(indices)) != len(indices) or any(
                i < 0 or i >= len(comments) for i in indices):
            raise HTTPException(422, "Check reviewer name and selected findings")
        impact = draft.get("impact", {})
        senior = senior_required(impact)
        if senior:
            require_senior(user)
        repo = draft.get("repo")
        if payload.publish and os.getenv("WEB_ONLY") == "1":
            raise HTTPException(403,"Publishing disabled on hosted dashboard")
        if payload.publish:
            if draft.get("analysis",{}).get("architecture",{}).get("violations"):
                raise HTTPException(409,"Restricted imports block publishing")
            if not payload.repo or not re.fullmatch(r"[\w.-]+/[\w.-]+", payload.repo) or payload.repo != repo:
                raise HTTPException(400, "Repository must match the draft")
            token = os.getenv("DASHBOARD_PUBLISH_TOKEN")
            if not token or not secrets.compare_digest(x_publish_token.encode(), token.encode()):
                raise HTTPException(403, "Publishing disabled or invalid authorization")
        result = dict(pr_number=pr_number, repo=repo, draft_id=draft["draft_id"],
                      approved_at=datetime.now(timezone.utc).isoformat(),
                      approved_by=name, role=user["role"], identity_verified=True,
                      senior_reviewer=name if senior else None, impact=impact,
                      summary=draft.get("summary", ""), approved_indices=indices,
                      approved_comments=[comments[i] for i in indices],
                      suggested_tests=draft.get("suggested_tests", []))
        key = db.save_approval(result)
        if db.export_enabled():
            path = approved_path(pr_number)
            if path.exists():
                prior = path.read_bytes()
                archive = path.with_name(f"{path.stem}_{hashlib.sha256(prior).hexdigest()}.json")
                if not archive.exists():
                    archive.write_bytes(prior)
            with NamedTemporaryFile("w", dir=REVIEWS_DIR, encoding="utf-8", delete=False) as tmp:
                json.dump(result, tmp, indent=2)
            Path(tmp.name).replace(path)
        url = None
        if payload.publish:
            try:
                response = publish_pr_review(repo, pr_number, result, dry_run=False, confirmed=True)
                if not response:
                    raise ValueError("Missing GitHub response")
                url = response["html_url"]
                db.mark_published(key, url)
            except (requests.RequestException, RuntimeError, KeyError, TypeError, ValueError):
                raise HTTPException(502, "Approval saved. Check GitHub before retrying publication.")
        return dict(status="approved", approved_count=len(indices), approval_id=key, saved_to=str(db.DB_PATH), published_url=url)


@app.get("/api/metrics")
def get_metrics():
    return db.recent_runs()


@app.get("/healthz")
def readiness():
    db.init_db()
    return {"status": "ready"}


@app.get("/api/approvals")
def approval_history():
    db.init_db()
    with db.connect() as conn:
        rows = conn.execute("""SELECT pr_number, repo, approved_by, role, created_at,
                             approved_comments_json FROM approvals ORDER BY id DESC LIMIT 25""")
        return [dict(pr_number=pr, repo=repo, reviewer=name, role=role, timestamp=stamp,
                     count=len(json.loads(comments))) for pr, repo, name, role, stamp, comments in rows]


@app.post("/api/demo/run")
def run_demo(user: dict = Depends(require_reviewer)):
    """Replay the sample finding checks without overwriting the signed draft."""
    from time import perf_counter
    start = perf_counter()
    draft = get_review(900001)
    comments = draft.get("comments", [])
    risk = draft.get("impact", {})
    if not comments or not risk.get("risk_level"):
        raise HTTPException(422, "Demo draft needs findings and a risk level")
    row = dict(timestamp=db.now(), repo=draft.get("repo"), pr_number=900001,
               model="Demo replay", status="Sample checked", provider="demo",
               total_comments=len(comments), approved_comments=None,
               latency_sec=round(perf_counter()-start, 4), reindexed_files=0,
               secret_hits=0, senior_required=senior_required(risk))
    db.save_run(row)
    return row


class RunInfo(BaseModel):
    timestamp: datetime
    model: str = Field(max_length=160)
    provider: str = Field(max_length=80)
    latency_sec: float = Field(ge=0, allow_inf_nan=False)
    reindexed_files: int = Field(ge=0)
    secret_hits: int = Field(ge=0)


class ImportDraft(BaseModel):
    run: RunInfo | None = None
    repo: str = Field(pattern=r"^[\w.-]+/[\w.-]+$")
    summary: str
    comments: list[dict]
    impact: dict
    analysis: dict | None = None
    suggested_tests: list[str | dict] = Field(default_factory=list)
    agents: list[dict] = Field(default_factory=list)


@app.post("/api/import/{number}")
def import_draft(number: int, draft: ImportDraft, user: dict = Depends(require_reviewer)):
    require_senior(user)
    if os.getenv("WEB_ONLY") != "1" or number <= 0:
        raise HTTPException(404)
    raw = draft.model_dump_json(exclude_none=True, exclude={"run"})
    if len(raw.encode()) > 2_000_000:
        raise HTTPException(413)
    with lock:
        REVIEWS_DIR.mkdir(parents=True,exist_ok=True)
        dest = REVIEWS_DIR / f"pr_{number}_draft.json"
        if dest.exists() and get_review(number)["repo"] != draft.repo:
            raise HTTPException(409,"PR number already used by another repository")
        with NamedTemporaryFile("w",encoding="utf8",dir=REVIEWS_DIR,delete=False) as tmp:
            tmp.write(raw)
        os.replace(tmp.name,dest)
        if draft.run:
            record = draft.run.model_dump(mode="json")
            record.update(repo=draft.repo, pr_number=number, status="draft",
                          total_comments=len(draft.comments), approved_comments=None)
            db.import_run(record)
    return {"imported": number}
