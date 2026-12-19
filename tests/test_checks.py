from src.checks.security import audit


def test_advisories(tmp_path, monkeypatch):
    from unittest.mock import Mock

    (tmp_path / "requirements.txt").write_text("example==1.2\nother>=1")
    (tmp_path / "package-lock.json").write_text(
        '{"packages":{"node_modules/x":{"version":"1.1.0"}}}'
    )
    assert audit(tmp_path)["packages"] == 2
    response = Mock()
    response.json.return_value = {"results": [{"vulns": [{"id": "TEST-1"}]}, {}]}
    monkeypatch.setattr(
        "src.checks.security.requests.post", Mock(return_value=response)
    )
    result = audit(tmp_path, True)
    assert result["status"] == "findings" and result["skipped"] == 1
    assert result["findings"][0]["advisory"] == "TEST-1"


def test_graph_and_changes(tmp_path):
    from src.checks.architecture import analyze

    old = tmp_path / "base"
    new = tmp_path / "head"
    old.mkdir()
    new.mkdir()
    (old / "a.py").write_text("def run(a): pass")
    (new / "a.py").write_text("import b\ndef run(a,b=[]): pass")
    (new / "b.py").write_text("import a")
    (new / "foo.ts").write_text(
        "import {bar} from './bar';export function foo(a:number){}"
    )
    (new / "bar.ts").write_text("import {foo} from './foo';export function bar(){}")
    (old / "foo.ts").write_text("export function foo(){}")
    r = analyze(new, old, [{"from": "a.py", "deny": "b.py"}])
    assert len(r["cycles"]) == 2 and len(r["violations"]) == 1
    assert len(r["api_changes"]) == 2 and len(r["warnings"]) == 1


def test_agents(monkeypatch):
    from src.review import agents

    calls = []

    def respond(items, **kwargs):
        calls.append(items[0])
        return {
            "comments": [{"file": "x", "issue": "one"}],
            "suggested_tests": ["check"],
        }

    monkeypatch.setattr(agents, "generate_pr_review", respond)
    out = agents.coordinate(
        [],
        "mock",
        {},
        {
            "checks": [],
            "architecture": {"warnings": [], "api_changes": []},
            "dependencies": {"findings": []},
        },
    )
    assert len(calls) == 5 and calls[-1]["risks"] == ["one"]
    assert len(out["comments"]) == 1 and out["suggested_tests"] == ["check"]


def test_patch(tmp_path):
    import hashlib
    import subprocess

    import pytest
    from fastapi import HTTPException

    from src.checks.fixes import apply, propose

    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
    target = tmp_path / "code.py"
    target.write_text("import os\n\nvalue=1  \n")
    patch = propose(target, "code.py").encode()
    assert b"-value=1  " in patch
    digest = hashlib.sha256(patch).hexdigest()
    with pytest.raises(HTTPException):
        apply(tmp_path, patch, "test-standard", digest)
    apply(tmp_path, patch, "test-senior", digest)
    assert "import os" in target.read_text() and "1  " not in target.read_text()


def test_tool_allowlist():
    import pytest
    from src.checks.process import run
    with pytest.raises(ValueError):
        run(["git", "-C", ".", "push"])
    with pytest.raises(ValueError):
        run(["unknown-tool"])
