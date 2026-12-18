import json
from pathlib import Path
import requests
from config.config import GITHUB_TOKEN

def format_review_markdown(approved_data: dict) -> str:
    lines = ["## Automated Codebase-Aware PR Review\n"]
    if approved_data.get("summary"):
        lines.append(f"**Summary:** {approved_data['summary']}\n")

    comments = approved_data.get("approved_comments", [])
    if comments:
        lines.append("### Findings")
        for c in comments:
            sev = c.get("severity", "medium").upper()
            cat = c.get("category", "general")
            lines.append(
                f"- **[{sev} | {cat}] `{c.get('file', 'unknown')}`**: "
                f"{c.get('issue', '')} — *Fix:* {c.get('suggestion', '')}"
            )
    else:
        lines.append("No blocking issues approved for posting.")

    tests = approved_data.get("suggested_tests", [])
    if tests:
        lines.append("\n### Suggested Tests")
        for t in tests:
            if isinstance(t, dict):
                lines.append(f"- **`{t.get('target_symbol', 'symbol')}`**: {t.get('test_case', '')}")
            else:
                lines.append(f"- {t}")

    return "\n".join(lines)

def publish_pr_review(repo_slug: str, pr_number: int, approved_path: Path | dict, dry_run: bool = True, *, confirmed: bool = False) -> dict | None:
    approved_data = approved_path if isinstance(approved_path, dict) else json.loads(approved_path.read_text(encoding="utf-8"))
    if not dry_run and approved_data.get("impact", {}).get("require_manual_approval"):
        if not (approved_data.get("senior_reviewer") or "").strip():
            raise ValueError("Senior sign-off required")
    body = format_review_markdown(approved_data)

    if dry_run:
        print("\n--- DRY RUN (Not posted to GitHub) ---\n")
        print(body)
        return None

    print(body)
    if not confirmed and input("Publish this entire review to GitHub? [y/N] ").strip().lower() != "y":
        return None

    if not GITHUB_TOKEN:
        raise RuntimeError("GITHUB_TOKEN is missing in config/config.env")

    url = f"https://api.github.com/repos/{repo_slug}/pulls/{pr_number}/reviews"
    headers = {
        "Authorization": f"token {GITHUB_TOKEN}",
        "Accept": "application/vnd.github+json",
    }
    resp = requests.post(url, headers=headers, json={"body": body, "event": "COMMENT"}, timeout=30)
    resp.raise_for_status()
    data = resp.json()
    print(f"Published review to GitHub: {data.get('html_url')}")
    return data
