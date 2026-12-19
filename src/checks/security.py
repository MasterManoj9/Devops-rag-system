"""Read only pinned dependencies. Never execute a package manager on the checkout."""

import json
import re
import tomllib
from pathlib import Path

import requests


def inventory(root):
    packages, skipped = set(), []
    for path in Path(root).rglob("*"):
        if path.is_symlink() or set(path.parts) & {
            ".git",
            "node_modules",
            "venv",
            ".venv",
        }:
            continue
        name = path.name
        if name not in {
            "package-lock.json",
            "poetry.lock",
            "uv.lock",
            "Pipfile.lock",
        } and not path.match("requirements*.txt"):
            continue
        try:
            raw = path.read_text(encoding="utf-8")
            if name == "package-lock.json":
                lock = json.loads(raw)
                for key, item in lock["packages"].items():
                    if "node_modules/" in key and item.get("version"):
                        packages.add(
                            (
                                "npm",
                                item.get("name") or key.split("node_modules/")[-1],
                                item["version"],
                            )
                        )
            elif name in {"poetry.lock", "uv.lock"}:
                for item in tomllib.loads(raw)["package"]:
                    if "version" in item:
                        packages.add(("PyPI", item["name"], item["version"]))
            else:
                if name == "Pipfile.lock":
                    lock = json.loads(raw)
                    lines = [
                        key + item.get("version", "")
                        for group in ("default", "develop")
                        for key, item in lock.get(group, {}).items()
                    ]
                else:
                    lines = raw.splitlines()
                for line in lines:
                    line = line.split("#")[0].strip()
                    if not line:
                        continue
                    match = re.fullmatch(
                        r"([\w.-]+)(?:\[[^\]]+\])?\s*==\s*([\w.+-]+)(?:\s*;.*)?", line
                    )
                    if match:
                        packages.add(("PyPI", *match.groups()))
                    else:
                        skipped.append(str(path.relative_to(root)))
        except (KeyError, ValueError, OSError, TypeError, AttributeError):
            skipped.append(str(path.relative_to(root)))
    return sorted(packages), skipped


def audit(root, online=False):
    packages, skipped = inventory(root)
    result = dict(
        packages=len(packages), skipped=len(skipped), findings=[], status="offline"
    )
    if not packages:
        return dict(result, status="no pins")
    if not online:
        return result
    try:
        for offset in range(0, len(packages), 100):
            batch = packages[offset : offset + 100]
            response = requests.post(
                "https://api.osv.dev/v1/querybatch",
                timeout=25,
                json={
                    "queries": [
                        {"package": {"ecosystem": e, "name": n}, "version": v}
                        for e, n, v in batch
                    ]
                },
            )
            response.raise_for_status()
            for (_, name, version), row in zip(
                batch, response.json()["results"], strict=True
            ):
                for issue in row.get("vulns", []):
                    result["findings"].append(
                        dict(package=name, version=version, advisory=issue["id"])
                    )
        result["status"] = (
            "findings" if result["findings"] else "partial" if skipped else "passed"
        )
    except (ValueError, KeyError, TypeError, requests.RequestException):
        result["status"] = "unavailable"
    return result
