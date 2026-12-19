import json
import hashlib
import hmac
from src.storage import db
from src.api.auth import sign
from unittest.mock import Mock

import pytest
from fastapi.testclient import TestClient

from src.api import app as api

DRAFT = "/api/reviews/6176"
SAVE = DRAFT + "/approve"
FORM = {"reviewer": "Tester", "approved_indices": [1], "senior_signoff": True}


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(api, "REVIEWS_DIR", tmp_path)
    monkeypatch.setattr(api, "METRICS_PATH", tmp_path / "runs.jsonl")
    monkeypatch.delenv("DASHBOARD_PUBLISH_TOKEN", raising=False)
    monkeypatch.setattr(api, "publish_pr_review", Mock(side_effect=AssertionError("unexpected publish")))
    draft = {"repo": "pallets/flask", "summary": "Test", "comments": [{"issue": "one"}, {"issue": "two"}],
             "impact": {"risk_level": "CRITICAL", "impact_score": 92.0, "require_manual_approval": True}}
    (tmp_path / "pr_6176_draft.json").write_text(json.dumps(draft))
    with TestClient(api.app) as test:
        test.headers["Authorization"] = "Bearer test-senior"
        yield test


def test_queue(client):
    html = client.get("/").text
    assert "Approval queue" in html
    assert 'maxlength="100"' not in html and "Bearer " in html
    item, = client.get("/api/reviews").json()
    assert (item["pr_number"], item["risk_level"], item["comment_count"]) == (6176, "CRITICAL", 2)
    assert client.get(DRAFT).json()["impact"]["impact_score"] == 92
    assert client.get("/api/reviews/123").status_code == 404


def test_metrics(client):
    metrics = db.DB_PATH.parent / "metrics"
    metrics.mkdir()
    (metrics / "runs.jsonl").write_text("\n".join(json.dumps({"run": i}) for i in range(30)) + "\n{")
    assert [r["run"] for r in client.get("/api/metrics").json()] == list(range(5, 30))


def test_save(client, tmp_path):
    path = tmp_path / "pr_6176_approved.json"
    path.write_text("{}")
    assert not client.get("/api/reviews").json()[0]["approved"]
    response = client.post(SAVE, json=FORM)
    assert response.json()["approved_count"] == 1
    data = json.loads(path.read_text())
    assert data["approved_comments"] == [{"issue": "two"}]
    assert data["senior_reviewer"] == data["approved_by"] == "Example Reviewer"
    assert data["identity_verified"]
    assert client.get("/api/reviews").json()[0]["approved"]
    assert next(tmp_path.glob("pr_6176_approved_*.json")).read_text() == "{}"
    api.publish_pr_review.assert_not_called()


@pytest.mark.parametrize("change,status", [
    ({"approved_indices": [99]}, 422),
    ({"approved_indices": [-1]}, 422), ({"approved_indices": [0, 0]}, 422),
    ({"draft_id": "stale"}, 409), ({"publish": True}, 400),
    ({"publish": True, "repo": "pallets/flask"}, 403),
])
def test_reject(client, change, status):
    assert client.post(SAVE, json=FORM | change).status_code == status
    assert not api.approved_path(6176).exists()


def test_publish_mock(client, monkeypatch):
    monkeypatch.setenv("DASHBOARD_PUBLISH_TOKEN", "test")
    publish = Mock(return_value={"html_url": "https://example.org/review"})
    monkeypatch.setattr(api, "publish_pr_review", publish)
    response = client.post(SAVE, json=FORM | {"repo": "pallets/flask", "publish": True},
                           headers={"X-Publish-Token": "test"})
    assert response.json()["published_url"] == "https://example.org/review"
    publish.assert_called_once()
    assert publish.call_args.args[:2] == ("pallets/flask", 6176)
    assert publish.call_args.args[2]["identity_verified"]
    assert publish.call_args.kwargs == {"dry_run": False, "confirmed": True}
    with db.connect() as conn:
        assert conn.execute("SELECT published_url FROM approvals").fetchone()[0] == "https://example.org/review"


def test_auth_and_expiry(client):
    del client.headers["Authorization"]
    assert client.post(SAVE, json=FORM).status_code == 401
    senior = {"name": "Admin", "role": "senior"}
    token = sign(senior)
    for bad in ("fake", "test-standard", sign(senior, -1), token + "x"):
        assert client.post(SAVE, json=FORM, headers={"Authorization": "Bearer "+bad}).status_code == 403
    assert client.post(SAVE, json=FORM, headers={"Authorization": "Bearer "+token}).status_code == 200
    with db.connect() as conn:
        assert conn.execute("SELECT approved_by,role,identity_verified FROM approvals").fetchall() == [
            ("Admin", "senior", 1)]


def test_concurrent_standard_approvals(client, monkeypatch):
    from concurrent.futures import ThreadPoolExecutor
    monkeypatch.setenv("EXPORT_JSON", "0")
    (api.REVIEWS_DIR / "pr_1_draft.json").write_text('{"impact":{"risk_level":"LOW"}}')
    def approve(_):
        return client.post("/api/reviews/1/approve", json={}, headers={"Authorization": "Bearer test-standard"}).status_code
    with ThreadPoolExecutor(4) as pool:
        assert list(pool.map(approve, range(8))) == [200]*8
    with db.connect() as conn:
        assert conn.execute("SELECT count(*) FROM approvals WHERE approved_by='Member'").fetchone()[0] == 8
    assert not api.approved_path(1).exists()


def test_webhook(client, monkeypatch):
    pipeline = Mock()
    monkeypatch.setattr("src.main.run_pipeline_ci", pipeline)
    body = json.dumps({"repository": {"full_name": "reduxjs/redux"}, "action": "opened",
                       "pull_request": {"number": 4971}}).encode()
    headers = {"Content-Type":"application/json", "X-GitHub-Event": "pull_request"}
    url = "/api/webhooks/github"
    assert client.post(url, content=body, headers=headers).status_code == 401
    headers["X-Hub-Signature-256"] = "sha256="+hmac.new(b"test-hook", body, hashlib.sha256).hexdigest()
    assert client.post(url, content=body+b" ", headers=headers).status_code == 401
    pipeline.assert_not_called()
    response = client.post(url, content=body, headers=headers)
    assert response.status_code == 200 and response.json()["status"] == "queued"
    assert client.post(url, content=body, headers=headers).json()["status"] == "duplicate"
    pipeline.assert_called_once_with("reduxjs/redux", 4971)

def test_ollama_memory_retry(monkeypatch):
    from src.review import reviewer
    monkeypatch.setenv("LLM_PROVIDER", "ollama")
    success = Mock(status_code=200)
    success.json.return_value = {"message": {"content": '{"comments":[]}'}}
    post = Mock(side_effect=[Mock(status_code=500, text="CUDA out of memory"), success])
    monkeypatch.setattr(reviewer.requests, "post", post)
    assert reviewer.generate_pr_review([])["comments"] == []
    assert post.call_args.kwargs["json"]["options"]["num_gpu"] == 0


def test_legacy_migration(tmp_path):
    reviews = tmp_path / "reviews"
    reviews.mkdir()
    (reviews / "pr_9_approved.json").write_text('{"identity_verified":true,"approved_by":"Old"}')
    db.init_db()
    db.init_db()
    with db.connect() as conn:
        assert conn.execute("SELECT approved_by, identity_verified FROM approvals").fetchall() == [("Old", 0)]

def test_private_queue(client,monkeypatch):
    monkeypatch.setenv('PRIVATE_DASHBOARD','1')
    assert client.get('/api/reviews').status_code==200
    del client.headers['Authorization']
    assert client.get('/healthz').status_code==200
    for route in ('/api/reviews','/api/metrics',DRAFT):
        assert client.get(route).status_code==401
    assert client.get('/api/metrics',headers={'Authorization':'Bearer bad'}).status_code==403


def test_architecture_publish_gate(client):
    path=api.REVIEWS_DIR/'pr_6176_draft.json'
    draft=json.loads(path.read_bytes())
    draft['analysis']={'architecture':{'violations':[{'issue':'policy'}]}}
    path.write_text(json.dumps(draft))
    assert client.post(SAVE,json=FORM|{'publish':True,'repo':'pallets/flask'}).status_code==409
    api.publish_pr_review.assert_not_called()


def test_private_import(client,monkeypatch):
    data = client.get(DRAFT).json()
    data["suggested_tests"] = ["Check input"]
    assert client.post("/api/import/5",json=data).status_code == 404
    monkeypatch.setenv("WEB_ONLY","1")
    assert client.post("/api/import/5",json=data).status_code == 200
    assert client.get("/api/reviews/5").json()["suggested_tests"] == ["Check input"]
    assert client.get("/api/reviews/5").json()["summary"] == "Test"
    assert client.post("/api/import/5",json=dict(data,repo="example/test")).status_code == 409
    assert client.post(SAVE,json=dict(FORM,publish=True)).status_code == 403
    assert client.post("/api/import/6",json=data,headers={"Authorization":"Bearer invalid"}).status_code == 403


def test_import_run_once(client, monkeypatch):
    monkeypatch.setenv("WEB_ONLY", "1")
    data = client.get(DRAFT).json()
    data["run"] = dict(timestamp="2026-12-19T00:00:00Z", model="example", provider="ollama",
                       latency_sec=2.1, reindexed_files=4, secret_hits=0)
    for _ in range(2):
        assert client.post("/api/import/5", json=data).status_code == 200
    row, = client.get("/api/metrics").json()
    assert row["pr_number"] == 5 and row["total_comments"] == 2


def test_demo_keeps_signoff(client, monkeypatch):
    monkeypatch.setenv("WEB_ONLY", "1")
    assert client.post("/api/import/900001", json=client.get(DRAFT).json()).is_success
    assert client.post("/api/reviews/900001/approve", json=FORM).is_success
    before = client.get("/api/approvals").json()
    assert before[0]["count"] == 1 and client.get("/api/metrics").json() == []
    assert client.post("/api/demo/run", json={}).is_success
    assert client.get("/api/metrics").json()[0]["provider"] == "demo"
    assert client.get("/api/approvals").json() == before
    del client.headers["Authorization"]
    assert client.post("/api/demo/run", json={}).status_code == 401
