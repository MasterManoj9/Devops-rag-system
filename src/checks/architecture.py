import ast
import fnmatch
import posixpath
import re
from pathlib import Path

from src.checks.runner import EXCLUDED
from src.parsing.treesitter_parser import extract_multilang_chunks


def sources(root):
    return {
        p.relative_to(root).as_posix(): p
        for p in Path(root).rglob("*")
        if p.suffix in {".py", ".js", ".ts", ".tsx"}
        and p.is_file()
        and not p.is_symlink()
        and not EXCLUDED.intersection(p.relative_to(root).parts)
    }


def describe(path, root):
    source = path.read_text(encoding="utf8", errors="replace")
    imports, exports, warnings = [], {}, []
    if path.suffix != ".py":
        imports = re.findall(
            r"""(?:\bfrom\s*|\bimport\s*|\brequire\s*\(\s*)['"]([^'"]+)""", source
        )
        public = set(
            re.findall(
                r"export\s+(?:default\s+)?(?:async\s+)?(?:function|class|const|let)\s+(\w+)",
                source,
            )
        )
        for row in extract_multilang_chunks(path, root):
            if row["symbol"] in public:
                exports[row["symbol"]] = (
                    row["code"].split("{")[0].split("=>")[0].strip()
                )
        return imports, exports, warnings
    try:
        tree = ast.parse(source)
    except SyntaxError as error:
        return [], {}, [f"Syntax error on line {error.lineno}"]
    for n in ast.walk(tree):
        if isinstance(n, ast.Import):
            imports.extend(a.name for a in n.names)
        if isinstance(n, ast.ImportFrom):
            imports.extend("." * n.level + (n.module or a.name) for a in n.names)
        if isinstance(n, (ast.For, ast.While, ast.AsyncFor)):
            if any(
                isinstance(c, (ast.For, ast.While, ast.AsyncFor)) and c != n
                for c in ast.walk(n)
            ):
                warnings.append(
                    f"Nested loop at line {n.lineno}. Check scaling with larger inputs."
                )
        if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)):
            if any(
                isinstance(d, (ast.Dict, ast.List, ast.Set)) for d in n.args.defaults
            ):
                warnings.append(f"Mutable default in {n.name} at line {n.lineno}")
            if isinstance(n, ast.AsyncFunctionDef) and any(
                isinstance(c, ast.Call)
                and ast.unparse(c.func)
                in {"time.sleep", "requests.get", "requests.post"}
                for c in ast.walk(n)
            ):
                warnings.append(f"Potential blocking I/O in async function {n.name}")

    def public_api(body, prefix=""):
        for item in body:
            if getattr(item, "name", "_").startswith("_"):
                continue
            if isinstance(item, ast.ClassDef):
                exports[prefix + item.name] = "class"
                public_api(item.body, item.name + ".")
            if isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef)):
                exports[prefix + item.name] = (
                    type(item).__name__ + ":" + ast.unparse(item.args)
                )

    public_api(tree.body)
    return imports, exports, warnings


def analyze(root, base=None, rules=()):
    files = sources(root)
    previous = sources(base) if base else {}
    modules = {}
    for name in files:
        stem = name.rsplit(".", 1)[0]
        modules[stem] = name
        if stem.endswith(("/__init__", "/index")):
            modules[stem.rsplit("/", 1)[0]] = name
    edges, violations, changes, warnings = set(), [], [], []
    public = {}
    for name, path in files.items():
        imports, public[name], notes = describe(path, root)
        warnings.extend({"file": name, "issue": issue} for issue in notes)
        for dep in imports:
            target = dep
            if name.endswith(".py"):
                level = len(dep) - len(dep.lstrip("."))
                target = dep[level:].replace(".", "/")
                if level:
                    target = posixpath.join(
                        posixpath.dirname(name), "../" * (level - 1), target
                    )
            elif dep.startswith("."):
                target = posixpath.join(posixpath.dirname(name), dep)
            key = posixpath.normpath(target)
            resolved = (
                modules.get(key)
                or modules.get("src/" + key)
                or (key if key in files else None)
            )
            if resolved and resolved != name:
                edges.add((name, resolved))
            for rule in rules:
                if fnmatch.fnmatchcase(name, rule["from"]) and any(
                    fnmatch.fnmatchcase(value, rule["deny"])
                    for value in (dep, resolved or key)
                ):
                    violations.append(
                        {"file": name, "issue": f"Restricted import of {dep}"}
                    )
    for name, path in previous.items():
        if name in files and path.read_bytes() == files[name].read_bytes():
            continue
        for symbol, signature in describe(path, base)[1].items():
            after = public.get(name, {}).get(symbol)
            if signature != after:
                changes.append(
                    {
                        "file": name,
                        "issue": symbol
                        + (" removed" if after is None else " signature changed"),
                    }
                )
    from graphlib import CycleError, TopologicalSorter

    graph = {name: set() for name in files}
    for a, b in edges:
        graph[a].add(b)
    cycles = []
    while True:
        try:
            TopologicalSorter(graph).prepare()
            break
        except CycleError as exc:
            cycle = exc.args[1][::-1]
            cycles.append(cycle)
            graph[cycle[0]].discard(cycle[1])
    return dict(
        edges=sorted(edges),
        cycles=cycles,
        violations=violations,
        api_changes=changes,
        warnings=warnings,
    )
