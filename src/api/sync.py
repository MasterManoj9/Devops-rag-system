"""Send a single inspected draft to a private review desk."""

import argparse
import json
from pathlib import Path
from urllib.parse import urlsplit

import requests
from dotenv import dotenv_values

from src.api.auth import sign


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("origin")
    parser.add_argument("number", type=int)
    args = parser.parse_args()
    target = urlsplit(args.origin)
    if (
        target.scheme != "https"
        or not target.hostname
        or target.username
        or target.path not in ("", "/")
        or target.query
        or target.fragment
        or args.number < 1
    ):
        parser.error("Expected an HTTPS origin and positive PR number")
    file = Path(f"data/reviews/pr_{args.number}_draft.json")
    draft = json.loads(file.read_text(encoding="utf8"))
    url = f"https://{target.netloc}/api/import/{args.number}"
    print(f"Inspect {file} for secrets, source and logs before uploading to {url}.")
    if (
        input("Type SEND to transfer this draft and replace its previous revision: ")
        != "SEND"
    ):
        return
    import os

    key = dotenv_values("config/railway.env").get("REVIEWER_SIGNING_KEY")
    if not key:
        parser.error("Missing cloud signing key")
    os.environ["REVIEWER_SIGNING_KEY"] = key
    token = sign(dict(name="draft transfer", role="senior"), seconds=60)
    response = requests.post(
        url,
        json=draft,
        headers={"Authorization": "Bearer " + token},
        timeout=45,
        allow_redirects=False,
    )
    if response.status_code != 200:
        raise SystemExit(f"Upload failed (HTTP {response.status_code})")
    print("Imported PR", response.json()["imported"])


if __name__ == "__main__":
    main()
