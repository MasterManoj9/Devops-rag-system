import json
import re
import os
from src.checks import process
import tempfile
from pathlib import Path

import requests

from src.checks.architecture import analyze
from src.checks.fixes import propose
from src.checks.runner import run_checks
from src.checks.security import audit
from src.ingestion.ingest_github import HEADERS


def checkout(repo, commit, dest):
    # Export regular blobs only. Avoid symlinks, submodules and checkout hooks.
    import tarfile

    with tempfile.TemporaryFile() as buf:
        process.run(
            ["git", "-C", str(repo), "archive", "--format=tar", commit],
            stdout=buf,
            check=True,
        )
        buf.seek(0)
        with tarfile.open(fileobj=buf) as tar:
            for item in tar:
                if not item.isfile():
                    continue
                path = (dest / item.name).resolve()
                if not path.is_relative_to(dest.resolve()):
                    raise ValueError("Unexpected archive path")
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(tar.extractfile(item).read())


def inspect_tree(head, base, files, execute=False, online=False, rules=()):
    graph = analyze(head, base, rules)
    checks = run_checks(head) if execute else []
    deps = audit(head, online)
    patches = []
    for item in files:
        rel = item["filename"]
        path = head / rel
        if path.resolve().is_relative_to(head.resolve()):
            patch = propose(path, rel)
            if patch:
                patches.append(patch)
    return dict(
        architecture=graph, checks=checks, dependencies=deps, patch="".join(patches)
    )


def inspect_pr(repo, slug, number, files, execute=False, online=False):
    response = requests.get(
        f"https://api.github.com/repos/{slug}/pulls/{number}",
        headers=HEADERS,
        timeout=30,
    )
    response.raise_for_status()
    info = response.json()
    head, base = info["head"]["sha"], info["base"]["sha"]
    if not all(re.fullmatch("[0-9a-f]{40}", sha) for sha in (base, head)):
        raise ValueError("Invalid PR revision")
    process.run(
        [
            "git",
            "-C",
            str(repo),
            "fetch",
            "--no-tags",
            "origin",
            f"refs/pull/{int(number)}/head",
            base,
        ],
        check=True,
        timeout=120,
    )
    rules_path = Path(os.getenv("ARCHITECTURE_RULES", "config/architecture.json"))
    rules = json.loads(rules_path.read_text()) if rules_path.exists() else []
    with tempfile.TemporaryDirectory() as tmp:
        new, old = Path(tmp) / "head", Path(tmp) / "base"
        checkout(repo, head, new)
        checkout(repo, base, old)
        result = inspect_tree(new, old, files, execute, online, rules)
        result.update(head=head, base=base)
        return result
