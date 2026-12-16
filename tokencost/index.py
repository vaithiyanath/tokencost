"""Incremental Git-scoped metadata index. Source is reread at retrieval time."""

import ast
import json
import os
import re
import subprocess
import time
from fnmatch import fnmatch

from .adapters import ADAPTER_ERRORS, serena
from .engine import estimate
from .store import SECRET, digest

DENY = re.compile(
    r"(?i)(^|/)(\.git|\.env[^/]*|\.aws|\.ssh|\.kube|\.config|\.venv|node_modules|__pycache__|dist|build|vendor|\.tokencost|\.npmrc|\.pypirc|\.netrc)(/|$)|secret|credential|password|token\.json|id_rsa|\.pem$|\.key$|\.p12$|\.tfstate"
)
EXTS = {
    ".py",
    ".js",
    ".mjs",
    ".ts",
    ".tsx",
    ".jsx",
    ".go",
    ".rs",
    ".java",
    ".md",
    ".txt",
    ".tf",
    ".yaml",
    ".yml",
    ".json",
}


def outline(text):
    tree = ast.parse(text)
    symbols = {}

    def walk(nodes, parent=""):
        for node in nodes:
            if isinstance(node, (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
                key = parent + node.name
                start = min([node.lineno] + [d.lineno for d in node.decorator_list])
                names = {
                    n.id
                    for n in ast.walk(node)
                    if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Load)
                }
                symbols[key] = [start, node.end_lineno, sorted(names)]
                if isinstance(node, ast.ClassDef):
                    walk(node.body, key + ".")
            elif isinstance(node, (ast.Import, ast.ImportFrom)):
                for alias in node.names:
                    symbols[alias.asname or alias.name.split(".")[0]] = [
                        node.lineno,
                        node.end_lineno,
                        [],
                    ]
            elif isinstance(node, (ast.Assign, ast.AnnAssign)):
                for name in ast.walk(node):
                    if isinstance(name, ast.Name) and isinstance(name.ctx, ast.Store):
                        symbols[name.id] = [node.lineno, node.end_lineno, []]

    walk(tree.body)
    return symbols


def scan(store, root):
    root = root.resolve()
    uid = digest(str(root))
    data = subprocess.check_output(
        [
            "git",
            "-C",
            str(root),
            "ls-files",
            "-z",
            "--cached",
            "--others",
            "--exclude-standard",
        ]
    )
    ignored = subprocess.run(
        ["git", "-C", str(root), "check-ignore", "--no-index", "--stdin", "-z"],
        input=data,
        check=False,
        capture_output=True,
    )
    if ignored.returncode not in (0, 1):
        raise ValueError("Could not validate ignored files")
    skip = set(ignored.stdout.split(b"\0"))
    old = {
        row[0]: row[1:]
        for row in store.db.execute(
            "SELECT path,stamp,hash,outline FROM files WHERE root=?", (uid,)
        )
    }
    result, changed = {}, []
    with store.db:
        for raw in sorted(set(data.split(b"\0")) - skip):
            name = os.fsdecode(raw)
            file = root / name
            if (
                not raw
                or DENY.search(name)
                or file.suffix not in EXTS
                or any(fnmatch(name, p) for p in store.settings["excludes"])
                or file.resolve() != file
                or not file.is_file()
                or file.stat().st_size > store.settings["max_bytes"]
            ):
                continue
            stat = file.stat()
            stamp = max(stat.st_mtime_ns, stat.st_ctime_ns)
            previous = old.pop(name, None)
            if previous and previous[0] == stamp:
                result[name] = (previous[1], json.loads(previous[2]))
                continue
            store.db.execute("DELETE FROM files WHERE root=? AND path=?", (uid, name))
            try:
                text = file.read_text(encoding="utf8")
            except (UnicodeError, OSError):
                continue
            if SECRET.search(text):
                continue
            key = digest(text)
            try:
                symbols = outline(text) if file.suffix == ".py" else {}
            except (SyntaxError, ValueError, RecursionError):
                symbols = {}
            if not previous or key != previous[1]:
                changed.append(name)
            result[name] = (key, symbols)
            store.db.execute(
                "INSERT INTO files VALUES(?,?,?,?,?,?)",
                (uid, name, stamp, key, json.dumps(symbols), time.time()),
            )
        store.db.executemany(
            "DELETE FROM files WHERE root=? AND path=?", [(uid, x) for x in old]
        )
    return result, changed, sorted(old)


def extract(text, symbol, symbols):
    selected = set()

    def visit(key):
        if key in selected or key not in symbols:
            return
        selected.add(key)
        for name in symbols[key][2]:
            visit(name)

    visit(symbol)
    lines = text.splitlines(keepends=True)
    spans = sorted({(symbols[k][0], symbols[k][1]) for k in selected})
    return "\n".join("".join(lines[start - 1 : end]) for start, end in spans), sorted(
        selected
    )


def context(store, root, symbol=None, use_serena=False):
    start = time.perf_counter()
    root = root.resolve()
    files, changed, deleted = scan(store, root)
    if not symbol:
        return {
            "files": {p: sorted(info[1]) for p, info in files.items()},
            "changed": changed,
            "removed": deleted,
        }
    matches = [p for p, (_, symbols) in files.items() if symbol in symbols]
    if len(matches) != 1:
        return {
            "matches": matches,
            "possible_files": [p for p in files if symbol.lower() in p.lower()],
        }
    path = matches[0]
    key, symbols = files[path]
    file = root / path
    if file.resolve() != file:
        raise ValueError("Path changed during retrieval")
    text = file.read_text(encoding="utf8")
    if digest(text) != key or SECRET.search(text):
        raise ValueError("Changed during retrieval, retry")
    body, names = extract(text, symbol, symbols)
    method = "retrieval"
    if use_serena:
        try:
            result = json.loads(serena(text, symbol.replace(".", "/")))
            match = next(
                row for row in result if row.get("body") and row["body"].strip() in body
            )
            if len(names) == 1 and match["body"].strip() == body.strip():
                body = match["body"]
                method = "serena"
        except ADAPTER_ERRORS:
            method = "retrieval"  # Keep the validated AST fallback.
    before, after = estimate(text), estimate(body)
    repeated = store.remember("symbol:" + digest(str(file)) + symbol, key)
    store.add(
        {
            "kind": "optimization",
            "method": method,
            "content_type": "symbol",
            "before": before,
            "after": after,
            "avoided": max(0, before - after),
            "duplicate": repeated,
            "hash": key,
            "latency_ms": (time.perf_counter() - start) * 1000,
        }
    )
    return {
        "path": path,
        "method": method,
        "dependencies": names,
        "content": body,
        "changed": path in changed,
        "repeated": repeated,
    }
