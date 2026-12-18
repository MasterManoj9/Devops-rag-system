import re

SECRET_PATTERNS = {
    "GitHub PAT": re.compile(r"gh[pousr]_[A-Za-z0-9_]{36,}"),
    "AWS Access Key": re.compile(r"AKIA[0-9A-Z]{16}"),
    "Private Key": re.compile(r"-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----"),
    "Generic Secret Assignment": re.compile(
        r"(?i)(api_key|secret|password|token)\s*=\s*['\"][^'\"]{8,}['\"]"
    ),
}

def scan_pr_secrets(pr_files: list[dict]) -> list[dict]:
    findings = []
    for f in pr_files:
        patch = f.get("patch", "")
        for line in patch.splitlines():
            if not line.startswith("+") or line.startswith("+++"):
                continue
            for label, pattern in SECRET_PATTERNS.items():
                if pattern.search(line):
                    findings.append({
                        "file": f["filename"],
                        "severity": "high",
                        "category": "security",
                        "issue": f"Possible hardcoded {label} detected in added line.",
                        "suggestion": "Move this credential to an environment variable or secret manager and rotate the key.",
                    })
    return findings
