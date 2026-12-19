import argparse
import json
import os
import time
from types import SimpleNamespace
from src.rag.embeddings import release_embedding_worker
from pathlib import Path
from src.ingestion.ingest_github import get_pr_files, sync_repo
from src.storage import db
from src.parsing.treesitter_parser import extract_multilang_chunks
from src.parsing.impact_scorer import score_pr_impact
from src.monitoring.metrics import log_review_run
from src.security.secret_scan import scan_pr_secrets
from src.review.reviewer import generate_pr_review
from src.review.approval import human_approval_gate
from src.integrations.github_publisher import publish_pr_review

if __name__ != "__mp_main__":
    from src.rag.pr_context import build_pr_context
    from src.rag.incremental_index import sync_incremental_index


def main():
    parser = argparse.ArgumentParser(description="Codebase-Aware DevOps PR Reviewer")
    parser.add_argument("--repo", required=True, help="GitHub repo slug (owner/repo)")
    parser.add_argument("--pr", type=int, required=True, help="Pull Request number")
    parser.add_argument("--model", default="qwen3:8b", help="Local Ollama model name")
    parser.add_argument("--publish", action="store_true", help="Post approved review to GitHub")
    parser.add_argument("--ci", action="store_true", help="Non-interactive mode (saves draft without prompting)")
    for option in ("checks","audit","agents","architecture"):
        parser.add_argument("--"+option, action="store_true", help="Enable "+option+" analysis")
    args = parser.parse_args()

    if args.ci and args.publish:
        parser.error("--ci produces drafts only")
    return run_pipeline(args)


def run_pipeline_ci(repo_slug, pr_number):
    return run_pipeline(SimpleNamespace(repo=repo_slug, pr=pr_number, ci=True,
                                       publish=False, model="qwen3:8b"))


def run_pipeline(args):
    start = time.perf_counter()
    provider = os.getenv("LLM_PROVIDER", "ollama").lower()
    model = args.model
    if provider == "openai_compat":
        model = os.getenv("LLM_MODEL") or model
    changed = total = hits = 0
    approved = None
    status = "failed"
    try:
        repo_dir = sync_repo(args.repo)
        pr_files = get_pr_files(args.repo, args.pr)
        index = db.ROOT / ("index" if args.repo == "pallets/flask" else
                           "index-redux" if args.repo == "reduxjs/redux" else
                           "indexes/" + args.repo.replace("/", "__"))
        changed, _ = sync_incremental_index(repo_dir, extract_multilang_chunks, index_dir=index)
        findings = scan_pr_secrets(pr_files)
        hits = len(findings)
        contexts = build_pr_context(pr_files, index_dir=index)
        release_embedding_worker()
        impact = score_pr_impact(contexts)
        def enabled(name):
            return getattr(args, name, False) or os.getenv("REVIEW_"+name.upper())=="1"

        evidence = None
        if any(enabled(key) for key in ("checks","audit","agents","architecture")):
            from src.checks.pipeline import inspect_pr
            evidence = inspect_pr(repo_dir,args.repo,args.pr,pr_files,enabled("checks"),enabled("audit"))
            graph = evidence["architecture"]
            if graph["violations"] or graph["cycles"] or graph["api_changes"]:
                impact["require_manual_approval"] = True
        if enabled("agents"):
            from src.review.agents import coordinate
            review = coordinate(contexts,model,impact,evidence)
        else:
            review = generate_pr_review(contexts, model_name=model, impact=impact)
        review.pop("analysis",None)
        if evidence is not None:
            review["analysis"] = evidence
            print("Architecture:", len(graph["violations"]), "violations,",len(graph["cycles"]), "cycles")
            print("Checks:", [(c["name"],c["status"]) for c in evidence["checks"]])
            patch_path = db.ROOT / "reviews" / f"pr_{args.pr}.patch"
            if not evidence["patch"]:
                patch_path.unlink(missing_ok=True)
            else:
                patch_path.parent.mkdir(parents=True,exist_ok=True)
                patch_path.write_bytes(evidence["patch"].encode("utf8"))
                print("Preview fixes:", patch_path)
            if graph["violations"] and args.publish:
                raise ValueError("Restricted imports block publishing")
        review["repo"] = args.repo
        review["impact"] = impact
        review["comments"] = findings + review["comments"]
        total = len(review["comments"])
        if args.ci:
            review["run"] = {
                "timestamp": db.now(), "model": model, "provider": provider,
                "latency_sec": round(time.perf_counter() - start, 3),
                "reindexed_files": changed, "secret_hits": hits,
            }
            draft_path = db.ROOT / "reviews" / f"pr_{args.pr}_draft.json"
            draft_path.parent.mkdir(parents=True, exist_ok=True)
            import tempfile
            with tempfile.NamedTemporaryFile("w", dir=draft_path.parent, delete=False, encoding="utf8") as tmp:
                json.dump(review, tmp, indent=2)
            Path(tmp.name).replace(draft_path)
            print(f"CI draft saved to {draft_path}")
            status = "draft"
            return

        result = human_approval_gate(review, args.pr)
        if result is None:
            status = "pending_senior_review"
            return
        approved = len(result["approved_comments"])
        posted = publish_pr_review(args.repo, args.pr, result, dry_run=not args.publish)
        if posted:
            db.mark_published(result["approval_id"], posted["html_url"])
        status = "published" if posted else "reviewed"
    finally:
        release_embedding_worker()
        log_review_run(args.repo, args.pr, model, time.perf_counter() - start,
                       changed, total, approved, hits, provider, status)


if __name__ == "__main__":
    main()
