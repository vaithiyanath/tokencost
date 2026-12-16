"""Paired offline context benchmarks. No model calls, no invented task outcomes."""

import csv
import json
import os
import tempfile
from hashlib import sha256
from pathlib import Path
from statistics import median
from time import perf_counter

from . import adapters, fixtures
from .engine import estimate, process
from .index import extract, outline
from .store import Store, digest

NAMES = (
    "Baseline",
    "RTK",
    "Serena",
    "Headroom",
    "RTK + Serena + Headroom",
    "TokenCost adaptive",
)


def counter():
    # Never ask tiktoken to populate a missing vocabulary over the network.
    if os.environ.get("TIKTOKEN_CACHE_DIR"):
        path = (
            Path(os.environ["TIKTOKEN_CACHE_DIR"])
            / "fb374d419588a4632f3f557e76b4b70aebbca790"
        )
        if (
            path.is_file()
            and sha256(path.read_bytes()).hexdigest()
            == "446a9538cb6c348e3516120d7c08b09f57c36495e2acfffe59a5bf8b0cfb1a2d"
        ):
            try:
                import tiktoken

                enc = tiktoken.get_encoding("o200k_base")
                return "o200k_base", lambda s: len(enc.encode_ordinary(s))
            except ImportError:
                pass
    return "local heuristic", estimate


def exercise(db, config, kind, text, symbol, enabled):
    if config == 0:
        return text, "original"
    if config == 5:
        if symbol:
            return extract(text, symbol, outline(text))[0], "AST"
        out, meta = process(db, text, {"kind": kind, "store_original": True})
        return out, meta["method"]
    if not enabled:
        return None, "external adapters disabled"
    if symbol:
        if config not in (2, 4):
            return text, "not applicable · passthrough"
        rows = json.loads(adapters.serena(text, symbol))
        return next(r["body"] for r in rows if r.get("body")), "serena"
    if config == 2 or (config == 1 and kind == "json"):
        return text, "not applicable · passthrough"
    methods = []
    candidate = text
    if config in (1, 4) and kind != "json":
        candidate = adapters.external("rtk", candidate)
        methods.append("rtk")
    if config in (3, 4):
        candidate = adapters.external("headroom", candidate)
        methods.append("headroom")
    return candidate, "+".join(methods)


def summarize(records):
    rows = []
    for name in NAMES:
        group = [r for r in records if r["name"] == name]
        active = [r for r in group if r["after"] is not None]
        before = sum(r["before"] for r in active)
        after = sum(r["after"] for r in active)
        applied = [r for r in active if "passthrough" not in r["applied"]]
        rows.append(
            {
                "name": name,
                "applied": len(applied),
                "applied_median_ms": median(r["overhead_ms"] for r in applied)
                if applied
                else None,
                "runs": len(active),
                "skipped": len(group) - len(active),
                "before": before,
                "after": after,
                "reduction": 1 - after / before if before else None,
                "passed": sum(r["evidence"] for r in active),
                "median_ms": median(r["overhead_ms"] for r in active)
                if active
                else None,
            }
        )
    return rows


def benchmark(store, out, repeat=3, enabled=False):
    if not 2 <= repeat <= 30:
        raise ValueError("Use 2–30 repeats")
    out.mkdir(parents=True, exist_ok=True)
    name, tokens = counter()
    for filename in ("benchmark.md", "benchmark.csv", "benchmark.json"):
        if (out / filename).exists():
            raise ValueError(
                "Choose a new --out directory to preserve prior benchmarks"
            )
    records = []
    with tempfile.TemporaryDirectory() as tmp:
        original = os.environ.get("TOKENCOST_HOME")
        os.environ["TOKENCOST_HOME"] = tmp
        try:
            scratch = Store()
        finally:
            if original is None:
                del os.environ["TOKENCOST_HOME"]
            else:
                os.environ["TOKENCOST_HOME"] = original
        try:
            for task, kind, text, symbol, markers in fixtures.cases():
                before = tokens(text)
                for i in range(repeat):
                    for cfg, method in enumerate(NAMES):
                        start = perf_counter()
                        try:
                            result, applied = exercise(
                                scratch, cfg, kind, text, symbol, enabled
                            )
                        except adapters.ADAPTER_ERRORS as exc:
                            result, applied = None, "unavailable: " + type(exc).__name__
                        elapsed = (perf_counter() - start) * 1000
                        after = tokens(result) if result is not None else None
                        evidence = (
                            None
                            if result is None
                            else all(m in result for m in markers)
                        )
                        if kind == "json" and result is not None:
                            try:
                                evidence = json.loads(result) == json.loads(text)
                            except ValueError:
                                evidence = False
                        records.append(
                            {
                                "name": method,
                                "task": task,
                                "trial": i + 1,
                                "snapshot": digest(text),
                                "applied": applied,
                                "before": before,
                                "after": after,
                                "evidence": evidence,
                                "overhead_ms": round(elapsed, 3),
                                "execution_ms": round(elapsed, 3),
                                "cached_tokens": None,
                                "output_tokens": None,
                                "total_tokens": None,
                                "estimated_cost": None,
                                "retries": None,
                                "completion": None,
                                "test_pass": None,
                                "accuracy": None,
                                "cost_per_success": None,
                            }
                        )
        finally:
            scratch.db.close()
    summary = {"encoding": name, "repeats": repeat, "rows": summarize(records)}
    (out / "benchmark.json").write_text(
        json.dumps(dict(summary, records=records), indent=2), encoding="utf8"
    )
    with (out / "benchmark.csv").open("w", newline="", encoding="utf8") as f:
        writer = csv.DictWriter(f, fieldnames=list(records[0]))
        writer.writeheader()
        writer.writerows(records)
    lines = [
        "# Offline context benchmark",
        "",
        f"{name}, {repeat} repeats. No model, provider cache or bill. Blank fields are unknown.",
        "Evidence checks only. Not a task accuracy or billed savings measurement.",
        "",
        "|Configuration|Runs|Skipped|Before|After|Reduction|Checks passed|Median ms|",
        "|---|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for r in summary["rows"]:
        reduction = "—" if r["reduction"] is None else f"{r['reduction']:.2%}"
        timing = "—" if r["median_ms"] is None else f"{r['median_ms']:.2f}"
        lines.append(
            f"|{r['name']}|{r['runs']}|{r['skipped']}|{r['before']}|{r['after']}|{reduction}|{r['passed']}|{timing}|"
        )
    (out / "benchmark.md").write_text("\n".join(lines) + "\n", encoding="utf8")
    with store.db:
        store.db.execute(
            "INSERT OR REPLACE INTO state VALUES('benchmark',?)", (json.dumps(summary),)
        )
    return summary
