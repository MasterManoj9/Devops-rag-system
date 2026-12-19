"""Bounded specialist reviews. A failed specialist never silently passes."""

from src.review.reviewer import generate_pr_review

SPECIALISTS = {
    "correctness": "Find concrete regressions and API compatibility problems. Cite changed lines.",
    "quality": "Review maintainability and clarity using lint and complexity evidence.",
    "security": "Review defensive configuration and remediation for reported policy findings. Do not repeat secrets.",
    "performance": "Review repeated work, scaling and blocking calls. Separate estimates from measurements.",
    "tests": "Design regression tests with inputs and expected outputs for changed behavior and gaps.",
}


def coordinate(contexts, model, impact, evidence):
    summaries, comments, tests, reports = [], [], [], []
    seen = set()
    for role, instruction in SPECIALISTS.items():
        task = {
            "specialist": role,
            "objective": instruction,
            "checks": [
                (c["name"], c["status"], c.get("coverage")) for c in evidence["checks"]
            ],
            "observations": evidence["architecture"]["warnings"][:6],
            "api": evidence["architecture"]["api_changes"][:6],
            "advisories": evidence["dependencies"]["findings"][:5],
        }
        if role == "tests":
            task["risks"] = [c.get("issue", "")[:200] for c in comments[:6]]
        result = generate_pr_review(
            [task, *contexts], model_name=model, impact=impact, focus=instruction
        )
        summaries.append(role.title() + " — " + str(result.get("summary", "")))
        reports.append({"role": role, "summary": result.get("summary", "")})
        for c in result["comments"]:
            key = (c.get("file"), c.get("issue"))
            if key not in seen:
                seen.add(key)
                comments.append(dict(c, agent=role))
        for case in result.get("suggested_tests") or []:
            if case not in tests:
                tests.append(case)
    return dict(
        summary=summaries[0], agents=reports, comments=comments, suggested_tests=tests
    )
