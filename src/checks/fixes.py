"""Generate deterministic Ruff fixes and apply an approved patch in a matching checkout."""

import argparse
import ast
import difflib
import hashlib
import os
from src.checks import process
import sys
from getpass import getpass
from pathlib import Path

from src.api.auth import require_reviewer, require_senior


def propose(path, relative):
    if (
        path.suffix != ".py"
        or path.is_symlink()
        or not path.is_file()
        or any(c in relative for c in "\r\n\t")
        or path.stat().st_size > 500000
    ):
        return ""
    before = path.read_text(encoding="utf8")
    result = process.run(
        [
            sys.executable,
            "-m",
            "ruff",
            "check",
            "--isolated",
            "--select",
            "F541,F632,E711,E712,UP008,W291,W293",
            "--fix",
            "--stdin-filename",
            relative,
            "-",
        ],
        input=before,
        text=True,
        capture_output=True,
        timeout=20,
    )
    after = result.stdout
    if (
        result.returncode > 1
        or not after.strip()
        or before == after
        or not before.endswith("\n")
    ):
        return ""
    ast.parse(after)
    return "".join(
        difflib.unified_diff(
            before.splitlines(True),
            after.splitlines(True),
            "a/" + relative,
            "b/" + relative,
        )
    )


def apply(root, patch, token, digest):
    require_senior(require_reviewer("Bearer " + token))
    if hashlib.sha256(patch).hexdigest() != digest:
        raise ValueError("Preview digest mismatch")
    cmd = ["git", "-C", str(root), "apply", "--whitespace=error"]
    process.run(cmd + ["--check", "-"], input=patch, check=True)
    process.run(cmd + ["-"], input=patch, check=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("checkout")
    parser.add_argument("patch", type=Path)
    parser.add_argument("--apply", action="store_true")
    args = parser.parse_args()
    data = args.patch.read_bytes()
    key = hashlib.sha256(data).hexdigest()
    print(data.decode("utf8"), key)
    if args.apply and input("Apply these changes locally? Type APPLY: ") == "APPLY":
        apply(
            args.checkout,
            data,
            os.getenv("REVIEWER_TOKEN") or getpass("Senior token: "),
            key,
        )
