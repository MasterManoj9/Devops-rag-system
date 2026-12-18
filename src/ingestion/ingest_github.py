from pathlib import Path
import git
import requests
from config.config import GITHUB_TOKEN

HEADERS = {"Authorization": f"token {GITHUB_TOKEN}"} if GITHUB_TOKEN else {}

def get_pr_files(repo_slug: str, pr_number: int) -> list[dict]:
    url = f"https://api.github.com/repos/{repo_slug}/pulls/{pr_number}/files"
    files = []
    page = 1
    while True:
        response = requests.get(url, headers=HEADERS, timeout=30,
                                params={"per_page": 100, "page": page})
        response.raise_for_status()
        for item in response.json():
            files.append({"filename": item["filename"], "status": item["status"],
                          "patch": item.get("patch") or ""})
        if "next" not in response.links:
            return files
        page += 1

def sync_repo(repo_slug: str, base_dir: str = "data/repos") -> Path:
    target_dir = Path(base_dir) / repo_slug.replace("/", "__")
    repo_url = f"https://github.com/{repo_slug}.git"
    if target_dir.exists():
        repo = git.Repo(target_dir)
        repo.remotes.origin.pull()
    else:
        target_dir.parent.mkdir(parents=True, exist_ok=True)
        git.Repo.clone_from(repo_url, target_dir)
    return target_dir
