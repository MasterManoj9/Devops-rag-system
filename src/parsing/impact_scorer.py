CRITICAL_PATH_HINTS = ("auth", "security", "crypto", "db", "database", "payment", "config", "api", "app.py")

def score_pr_impact(pr_contexts: list[dict]) -> dict:
    dependent_files = set()
    total_calls = 0
    touched_critical = set()
    seen_symbols = set()

    for ctx in pr_contexts:
        fname = ctx.get("filename", "")
        if any(hint in fname.lower() for hint in CRITICAL_PATH_HINTS):
            touched_critical.add(fname)

        for imp in ctx.get("impact_analysis", []):
            # The graph is keyed by name, so repeated symbols share the same callers.
            symbol = imp.get("symbol")
            if symbol:
                if symbol in seen_symbols:
                    continue
                seen_symbols.add(symbol)
            total_calls += imp.get("total_calls", 0)
            dependent_files.update(imp.get("dependent_files", []))

    score = len(dependent_files) * 2 + min(total_calls, 50) * 0.5 + len(touched_critical) * 5

    if score >= 25:
        level, require_manual = "CRITICAL", True
    elif score >= 15:
        level, require_manual = "HIGH", True
    elif score >= 6:
        level, require_manual = "MEDIUM", False
    else:
        level, require_manual = "LOW", False

    return {
        "impact_score": round(score, 1),
        "risk_level": level,
        "require_manual_approval": require_manual,
        "dependent_file_count": len(dependent_files),
        "total_call_sites": total_calls,
        "critical_files_touched": sorted(set(touched_critical)),
    }
