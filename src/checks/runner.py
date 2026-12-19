"""Run checks on a disposable source snapshot. No host mounts or network."""

import io
import re
import subprocess
import tarfile
import uuid
from pathlib import Path

IMAGE = "devops-rag-checks:1"
EXCLUDED = {
    ".git",
    ".venv",
    "venv",
    "node_modules",
    "__pycache__",
    "data",
    ".pytest_cache",
}
BOOT = """import tarfile,sys,os,subprocess
with tarfile.open(fileobj=sys.stdin.buffer,mode='r|') as archive:
    archive.extractall('/tmp/src',filter='data')
os.chdir('/tmp/src')
os.environ['PYTHONPATH']=os.getcwd()
import resource
resource.setrlimit(resource.RLIMIT_FSIZE,(16777216,16777216))
with open('/tmp/check-output','w+b') as f:
    code=subprocess.call(sys.argv[1:],stdout=f,stderr=subprocess.STDOUT)
    f.seek(max(0,f.tell()-65536))
    sys.stdout.buffer.write(f.read())
raise SystemExit(code)
"""


def snapshot(root):
    data = io.BytesIO()
    with tarfile.open(fileobj=data, mode="w") as tar:
        for path in Path(root).rglob("*"):
            rel = path.relative_to(root)
            if (
                EXCLUDED.intersection(rel.parts)
                or path.is_symlink()
                or not path.is_file()
                or path.name.startswith(".env")
                or path.suffix in {".pem", ".key", ".env", ".db"}
            ):
                continue
            if data.tell() + path.stat().st_size > 64000000:
                raise ValueError("Snapshot exceeds 64 MB")
            tar.add(path, arcname=rel.as_posix(), recursive=False)
    return data.getvalue()


def run_one(data, name, args):
    label = "review-" + uuid.uuid4().hex
    cmd = [
        "docker",
        "run",
        "--name",
        label,
        "--rm",
        "--pull=never",
        "-i",
        "--network=none",
        "--read-only",
        "--user=65534:65534",
        "--cap-drop=ALL",
        "--security-opt=no-new-privileges",
        "--pids-limit=100",
        "--memory=1g",
        "--cpus=1",
        "--tmpfs=/tmp:rw,nosuid,nodev,size=256m",
        "--log-driver=none",
        IMAGE,
        "python",
        "-I",
        "-c",
        BOOT,
        *args,
    ]
    try:
        result = subprocess.run(
            cmd,
            input=data,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            timeout=90,
        )
        log = result.stdout.decode(errors="replace")
        status = {0: "passed", 125: "unavailable"}.get(result.returncode, "failed")
        if args[0] == "pytest" and result.returncode == 5:
            status = "no tests"
        if args[0] == "node" and re.search(r"# tests 0\b", log):
            status = "no tests"
        coverage = re.search(
            r"(?m)^(?:TOTAL[^\n]*[ \t]|# all files\s*\|\s*)([\d.]+)%?", log
        )
        return dict(
            name=name,
            status=status,
            output=log[-3000:],
            coverage=float(coverage[1])
            if coverage and args[0] in {"pytest", "node"}
            else None,
        )
    except subprocess.TimeoutExpired:
        subprocess.run(["docker", "rm", "-f", label], capture_output=True, timeout=15)
        return dict(name=name, status="timeout")
    except OSError:
        return dict(name=name, status="unavailable")


def run_checks(root):
    data = snapshot(root)
    with tarfile.open(fileobj=io.BytesIO(data)) as archive:
        files = archive.getnames()
    commands = {}
    if any(f.endswith(".py") for f in files):
        commands.update(
            {
                "Security": ["bandit", "-q", "-x", "./tests", "-r", "."],
                "Lint": ["ruff", "check", "--isolated", "--select", "E4,E7,E9,F", "."],
                "Types": [
                    "mypy",
                    "--explicit-package-bases",
                    "--ignore-missing-imports",
                    ".",
                ],
                "Maintainability": ["radon", "mi", "-s", "."],
            }
        )
        groups = [
            d
            for d in ("unit", "integration", "api")
            if any(f.startswith("tests/" + d + "/") for f in files)
        ]
        for group in groups:
            commands[group.upper() if group == "api" else group.title()] = [
                "pytest",
                "-q",
                "tests/" + group,
            ]
        commands["Python suite"] = ["pytest", "-q", "--cov=.", "--cov-report=term"]
    if any(f.endswith((".js", ".ts", ".tsx", ".mjs")) for f in files):
        commands["JS lint"] = ["biome", "lint", "."]
        if "tsconfig.json" in files:
            commands["TS types"] = ["tsc", "--noEmit", "--pretty", "false"]
        commands["Node suite"] = ["node", "--experimental-test-coverage", "--test"]
    return [run_one(data, key, args) for key, args in commands.items()]
