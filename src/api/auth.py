"""Server-assigned reviewer roles, opaque credentials or expiring HMAC-signed tokens."""
import argparse
import base64
import hashlib
import hmac
import json
import os
import secrets
import time

from fastapi import Header, HTTPException
from config import config as config  # load server environment before validating tokens


def sign(user, seconds=28800):
    key = os.environ["REVIEWER_SIGNING_KEY"]
    if len(key) < 32:
        raise ValueError("Use a signing key of at least 32 characters")
    body = base64.urlsafe_b64encode(json.dumps(dict(user, exp=int(time.time()) + seconds,
                                                  nonce=secrets.token_hex(12))).encode()).decode()
    return body + "." + hmac.new(key.encode(), body.encode(), hashlib.sha256).hexdigest()


def require_reviewer(authorization: str | None = Header(default=None)):
    if not authorization or not authorization.startswith("Bearer ") or not authorization[7:].strip():
        raise HTTPException(401, "Missing Bearer token", headers={"WWW-Authenticate": "Bearer"})
    token = authorization[7:].strip()
    user = None
    try:
        mapping = json.loads(os.getenv("REVIEWER_TOKENS") or "{}")
        for value, identity in mapping.items():
            if secrets.compare_digest(value.encode(), token.encode()):
                user = identity
                break
        key = os.getenv("REVIEWER_SIGNING_KEY", "")
        if user is None and len(key) >= 32:
            body, signature = token.rsplit(".", 1)
            expected = hmac.new(key.encode(), body.encode(), hashlib.sha256).hexdigest()
            if hmac.compare_digest(expected, signature):
                user = json.loads(base64.urlsafe_b64decode(body))
                if user["exp"] <= time.time():
                    user = None
    except (ValueError, AttributeError, KeyError, TypeError):
        user = None
    if (not isinstance(user, dict) or user.get("role") not in ("senior", "reviewer")
            or not isinstance(user.get("name"), str) or not user["name"].strip()):
        raise HTTPException(403, "Invalid or expired reviewer token")
    return {"name": user["name"].strip(), "role": user["role"]}


def require_senior(user):
    if user["role"] != "senior":
        raise HTTPException(403, "Senior reviewer role required")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("name")
    parser.add_argument("role", choices=["senior", "reviewer"])
    parser.add_argument("--cloud", action="store_true")
    args = parser.parse_args()
    if args.cloud:
        from dotenv import dotenv_values
        key = dotenv_values("config/railway.env").get("REVIEWER_SIGNING_KEY")
        if not key:
            parser.error("Missing cloud signing key in config/railway.env")
        os.environ["REVIEWER_SIGNING_KEY"] = key
    print(sign(dict(name=args.name, role=args.role)))
