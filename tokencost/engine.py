"""Transform only designated tool output. Unknown formats and instructions pass through."""

import json
import re
import time
from collections import Counter
from time import perf_counter

from .adapters import ADAPTER_ERRORS, external
from .store import SECRET, digest, label

RISK = re.compile(
    r"(?i)\b(prod|production|destroy|delete|deleting|drain|replac\w*|depends_on|dependency|drop|force|rollback)\b|[-+]/[-+]|^\s*-\s"
)
KEEP = re.compile(
    r"(?i)error|warn|fail|oomkilled|crashloopbackoff|backoff|evict|unschedul|fatal|panic|exception|traceback|stack trace|exit|denied|timeout|killed|\.\w+:\d+|line \d+|^\s+at |^\s*[$+>]|[/\\]|\b(stage|resource|pod|container|namespace|commit)\b"
)
STAMP = re.compile(r"^(\d{4}-\d\d-\d\d[T ][\d:.+Z-]+\s+)(.+)")
TIGHT = re.compile(r'"(?:[^"\\]|\\.)*"|\s+')
TOKEN = re.compile(r"\w+|[^\w\s]|\s+", re.UNICODE)


def estimate(text):
    return sum(max(1, (len(t.encode()) + 3) // 4) for t in TOKEN.findall(text))


def identify(text):
    if text.lstrip().startswith(("{", "[")):
        return "json"
    if re.search(
        r"(?im)^\s*(Terraform will|Plan: |# .* will be |resource \"|module\.)", text
    ):
        return "terraform"
    if re.search(
        r"(?i)CrashLoopBackOff|OOMKilled|FailedScheduling|^Events:", text, re.MULTILINE
    ):
        return "kubernetes"
    if re.search(r"(?im)^##\[|^\[Pipeline\]|^Run |^=+ FAILURES|^npm (ERR|warn)", text):
        return "ci"
    if re.search(r"(?im)^(?:\d{4}-\d\d-\d\d\S+ )?(INFO|WARN|DEBUG|ERROR)\b", text):
        return "log"
    return "unknown"


def compact_log(text, kind):
    lines = text.splitlines()
    protected = set()
    for i, line in enumerate(lines):
        if KEEP.search(line) or RISK.search(line):
            protected.update((i - 1, i, i + 1))
    out = []
    i = 0
    while i < len(lines):
        match = STAMP.match(lines[i])
        body = match[2] if match else lines[i]
        j = i + 1
        if (
            re.search(r"(?i)error|exception", body)
            and kind in ("log", "ci")
            and not RISK.search(body)
        ):
            while j < len(lines) and lines[j] == lines[i]:
                j += 1
        elif i not in protected and body and not body.startswith((" ", "\t")):
            while j < len(lines) and j not in protected:
                if match:
                    other = STAMP.match(lines[j])
                    if not other or body != other[2]:
                        break
                elif body != lines[j]:
                    break
                j += 1
        if j - i >= 3:
            out.append(lines[i])
            out.append(f"[{j - i} occurrences total]")
            if match:
                out.append(lines[j - 1])
        else:
            out.extend(lines[i:j])
        i = j
    return "\n".join(out) + ("\n" if text.endswith("\n") else "")


def facts(text, kind):
    if kind == "terraform":
        return {
            name: len(re.findall(pattern, text, re.IGNORECASE | re.MULTILINE))
            for name, pattern in {
                "add": r"^\s*# .*will be created",
                "modify": r"^\s*# .*will be updated",
                "disruptive": r"^.*(?:must be replaced|will be destroyed|-/\+|\+/-|depends_on).*$",
            }.items()
        }
    if kind == "kubernetes":
        return {
            k: text.lower().count(k.lower())
            for k in [
                "CrashLoopBackOff",
                "OOMKilled",
                "FailedScheduling",
                "BackOff",
                "FailedMount",
            ]
        }
    if kind == "ci":
        return {
            "failed_stages": len(re.findall(r"(?im)^.*(?:stage|job).*fail.*$", text)),
            "exit_codes": len(
                re.findall(r"(?i)exit(?:ed)?(?: with)?(?: code)?[: ]+\d+", text)
            ),
        }
    return {}


def native(text, kind, fields):
    if kind == "json":
        value = json.loads(text)
        if fields:
            if not isinstance(value, list) or not all(
                isinstance(r, dict) and set(fields) <= r.keys() for r in value
            ):
                return text
            value = [{k: r[k] for k in fields} for r in value]
            return json.dumps(value, separators=(",", ":"), ensure_ascii=False)
        return TIGHT.sub(lambda m: m[0] if m[0].startswith('"') else "", text)
    if kind == "markdown" and not re.search(r"(?m)^([ \t]|~~~|```|<)", text):
        return re.sub(r"\n{3,}", "\n\n", text)
    if kind == "conversation":
        rows = json.loads(text)
        if not isinstance(rows, list) or len(rows) < 5:
            return text
        selected = []
        for row in rows[:-2]:
            if not isinstance(row, dict) or not isinstance(row.get("content"), str):
                return text
            body = row["content"]
            if (
                row.get("role") in ("assistant", "tool")
                and len(body) > 512
                and not KEEP.search(body)
                and not RISK.search(body)
            ):
                row = dict(row, content=body[:180] + " … [excerpt] … " + body[-120:])
            selected.append(row)
        return json.dumps(selected + rows[-2:], ensure_ascii=False)
    if kind in ("terminal", "log", "ci", "kubernetes", "terraform"):
        return compact_log(text, kind)
    return text


def process(store, text, options, save=True):
    start = perf_counter()
    cfg = store.settings
    mode = options.get("mode") or cfg["mode"]
    kind = options.get("kind", "auto")
    if kind == "auto":
        kind = identify(text)
    key = digest(text)
    secret = bool(SECRET.search(text))
    scope = store.scope(options)
    repeated = False
    repeated_blocks = 0
    if save and not secret:
        blocks = {digest(b) for b in re.split(r"\n\s*\n", text) if len(b) >= 128}
        if len(blocks) <= 256:
            for block in blocks:
                repeated_blocks += store.remember("block:" + digest(str(scope)), block)
        repeated = store.remember(json.dumps(scope, sort_keys=True) + kind, key)
    lines = text.splitlines()
    repetition = 1 - len(set(lines)) / max(len(lines), 1)
    critical = (
        options.get("critical")
        or kind in ("kubernetes", "terraform")
        or RISK.search(text)
    )
    if critical or options.get("complexity") == "complex":
        mode = "conservative"
    before = estimate(text)
    method = options.get("adapter", "native")
    fields = options.get("fields")
    recover = options.get("store_original") or cfg["originals"]
    reason = "kept"
    candidate = text
    minimum = {"conservative": 120, "balanced": 60, "aggressive": 20}[mode]
    if secret or kind in ("instructions", "code", "unknown"):
        reason = "protected"
    elif options.get("cached"):
        reason = "preserve provider prefix"
    elif len(text.encode()) > cfg["max_bytes"] or before < minimum:
        reason = "size policy"
    elif (fields or kind == "conversation") and mode != "aggressive":
        reason = "requires aggressive mode"
    elif not recover and (kind != "json" or fields):
        reason = "recovery disabled"
    elif critical and method != "native":
        reason = "critical workload"
    elif (
        kind in ("log", "terminal", "ci")
        and method == "native"
        and repetition == 0
        and not STAMP.search(text)
    ):
        reason = "no repetition"
    else:
        try:
            if method != "native" and kind in ("conversation", "markdown"):
                reason = "protected"
            elif method != "native" and recover:
                candidate = external(method, text, kind)
            elif method == "native":
                candidate = native(text, kind, fields)
            else:
                reason = "recovery disabled"
            if not isinstance(candidate, str) or not candidate.strip():
                raise ValueError("Empty candidate")
            if kind == "json" and not fields:
                if json.loads(text) != json.loads(candidate):
                    raise ValueError("Changed data")
            elif candidate != text:
                # Critical lines, including repeated failures, must survive verbatim.
                if kind == "json" and (KEEP.search(text) or RISK.search(text)):
                    raise ValueError("Protected structured fields")
                required = Counter(
                    line for line in lines if KEEP.search(line) or RISK.search(line)
                )
                if method == "native" and kind in ("log", "ci"):
                    # Only identical consecutive errors can be represented by a counted group.
                    for line in required:
                        if re.search(r"(?i)error|exception", line) and not RISK.search(
                            line
                        ):
                            required[line] = 1
                available = Counter(candidate.splitlines())
                if required - available:
                    raise ValueError("Lost evidence")
                if method != "native" and (
                    kind == "ci" or any("traceback" in l.lower() for l in lines)
                ):
                    raise ValueError("Preserve full trace")
        except ADAPTER_ERRORS:
            candidate = text
            reason = "validation fallback"
    after = estimate(candidate)
    elapsed = (perf_counter() - start) * 1000
    floor = {"conservative": 0.20, "balanced": 0.10, "aggressive": 0.03}[mode]
    if candidate != text and before - after < max(before * floor, 8, elapsed / 2):
        candidate, after, reason = text, before, "insufficient benefit"
    event = dict(
        kind="optimization",
        method=method if candidate != text else "passthrough",
        content_type=kind,
        mode=mode,
        before=before,
        after=after,
        avoided=before - after,
        duplicate=repeated,
        repeated_blocks=repeated_blocks,
        repetition=round(repetition, 4),
        latency_ms=round(elapsed, 3),
        reason="reduced" if candidate != text else reason,
        signals=facts(text, kind),
        exit_code=options.get("exit_code"),
        **scope,
    )
    if save and not secret:
        event["hash"] = key
        if recover:
            event["recovery"] = store.save_original(text)
        event["latency_ms"] = round((perf_counter() - start) * 1000, 3)
        store.add(event)
    return candidate, event


def prefix(store, provider, messages):
    """Compare exact ordered message hashes. Never reorder instructions or send requests."""
    provider = label(provider)
    if not isinstance(messages, list) or not all(isinstance(m, dict) for m in messages):
        raise ValueError("Expected an ordered array of messages")
    key = (
        "prefix:" + provider + ":" + digest(json.dumps(store.scope({}), sort_keys=True))
    )
    old = store.db.execute("SELECT body FROM state WHERE name=?", (key,)).fetchone()
    previous = json.loads(old[0])["hashes"] if old else []
    parts = [json.dumps(m, ensure_ascii=False, separators=(",", ":")) for m in messages]
    hashes = [digest(x) for x in parts]
    stable = 0
    for a, b in zip(hashes, previous):
        if a != b:
            break
        stable += 1
    with store.db:
        store.db.execute(
            "INSERT OR REPLACE INTO state VALUES(?,?)",
            (key, json.dumps({"ts": time.time(), "hashes": hashes})),
        )
    return {
        "stable_messages": stable,
        "dynamic_messages": len(parts) - stable,
        "stable_estimated_tokens": sum(map(estimate, parts[:stable])),
        "advice": {
            "claude": "Review cache breakpoints after stable content.",
            "gemini": "Evaluate explicit cache storage charges.",
            "vertex": "Evaluate explicit cache storage charges.",
        }.get(provider, "Keep the exact stable prefix unchanged when supported."),
    }
