"""Execute directly after building the check image. Uses no host checkout mounts."""

import tempfile
from pathlib import Path

from src.checks.runner import run_checks, run_one, snapshot


def main():
    with tempfile.TemporaryDirectory() as folder:
        root = Path(folder)
        for group, body in [
            ("unit", "assert add(1,2)==3"),
            ("integration", "assert add(add(1,1),1)==3"),
            ("api", 'assert TestClient(app).get("/").json()==3'),
        ]:
            directory = root / "tests" / group
            directory.mkdir(parents=True)
            imports = (
                "from calc import app\nfrom fastapi.testclient import TestClient"
                if group == "api"
                else "from calc import add"
            )
            (directory / f"test_{group}.py").write_text(
                imports + "\n\ndef test_ok():\n    " + body + "\n"
            )
        (root / "calc.py").write_text(
            'from fastapi import FastAPI\napp=FastAPI()\ndef add(x:int,y:int)->int:\n    return x+y\n@app.get("/")\ndef index():\n    return add(1,2)\n'
        )
        (root / "sum.test.js").write_text(
            "const test = require('node:test');test('sum',()=>require('node:assert').equal(1+2,3))"
        )
        (root / "tsconfig.json").write_text("{}")
        (root / "a.ts").write_text("export const value: number = 1")
        results = run_checks(root)
        for check in results:
            print(check["name"], check["status"], check.get("coverage"))
            assert check["status"] == "passed", check
        assert len(results) == 11
        assert [r["coverage"] for r in results if r["coverage"] is not None] == [
            100,
            100,
        ]
        (root / "tests/unit/test_failure.py").write_text(
            "def test_failure(): assert False"
        )
        assert (
            run_one(snapshot(root), "Unit", ["pytest", "-q", "tests/unit"])["status"]
            == "failed"
        )


if __name__ == "__main__":
    main()
