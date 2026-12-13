import os
import requests
from dotenv import load_dotenv
import git
import json

load_dotenv()

GITHUB_TOKEN = os.getenv("GITHUB_TOKEN")

def get_pr_diff(repo_url, pr_number):
    headers = {"Authorization": f"token {GITHUB_TOKEN}"}
    url = f"https://api.github.com/repos/{repo_url}/pulls/{pr_number}/commits"
    response = requests.get(url, headers=headers)
    if response.status_code == 200:
        return response.json()
    else:
        raise Exception(f"Failed to fetch PR diff: {response.text}")

def clone_repo(repo_url, clone_dir):
    repo = git.Repo.clone_from(repo_url, clone_dir)
    return repo

def parse_diff(diff):
    # Extract file changes (simplified example)
    files = []
    for line in diff.splitlines():
        if line.startswith("diff --git"):
            file_path = line.split()[2]
            files.append(file_path)
    return files

if __name__ == "__main__":
    repo_url = "owner/repo"  # Replace with actual repo
    pr_number = 123  # Replace with actual PR number
    diff = get_pr_diff(repo_url, pr_number)
    files = parse_diff(diff)
    print("Files changed:", files)
