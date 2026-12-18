import json
import os
from getpass import getpass
from src.api.auth import require_reviewer, require_senior
from src.storage import db
from pathlib import Path

def human_approval_gate(review: dict, pr_number: int, out_dir: str = "data/reviews") -> dict | None:
    impact = review["impact"]
    print(f"[{impact['risk_level']}] Impact {impact['impact_score']} | "
          f"{impact['dependent_file_count']} dependent files | "
          f"{impact['total_call_sites']} call sites")
    if impact["require_manual_approval"]:
        print("Senior review required before approval.")
    print(f"\n=== PR #{pr_number} Summary ===\n{review.get('summary', '')}\n")
    approved_comments = []

    for i, c in enumerate(review.get("comments", []), 1):
        sev = c.get("severity", "medium").upper()
        cat = c.get("category", "general")
        fpath = c.get("file", "unknown")
        issue = c.get("issue") or c.get("description") or c.get("message") or ""
        suggestion = c.get("suggestion") or c.get("fix") or ""
        print(f"[{i}] ({sev} | {cat}) {fpath}")
        print(f"    Issue: {issue}")
        print(f"    Fix:   {suggestion}")
        choice = input("    Action? [a]pprove / [s]kip: ").strip().lower()
        if choice == "a":
            approved_comments.append(c)

    print("Suggested tests:", review.get("suggested_tests", []))
    token = os.getenv("REVIEWER_TOKEN") or getpass("Reviewer token (blank to defer): ").strip()
    if not token:
        draft = Path(out_dir) / f"pr_{pr_number}_draft.json"
        draft.parent.mkdir(parents=True, exist_ok=True)
        draft.write_text(json.dumps(review, indent=2), encoding="utf-8")
        print(f"Pending review. Draft saved to {draft}")
        return None
    user = require_reviewer("Bearer " + token)
    senior = None
    if impact["require_manual_approval"] or impact["risk_level"] in ("HIGH", "CRITICAL"):
        require_senior(user)
        senior = user["name"]
    result = {
        "approved_by": user["name"], "role": user["role"], "identity_verified": True,
        "repo": review.get("repo"), "approved_at": db.now(),
        "impact": impact,
        "senior_reviewer": senior,
        "pr_number": pr_number,
        "summary": review.get("summary", ""),
        "approved_comments": approved_comments,
        "suggested_tests": review.get("suggested_tests", []),
    }
    result["approval_id"] = db.save_approval(result)
    if not db.export_enabled():
        return result
    out_path = Path(out_dir) / f"pr_{pr_number}_approved.json"
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(result, indent=2), encoding="utf-8")
    print(f"\nSaved {len(approved_comments)} approved comments to {out_path}")
    return result
