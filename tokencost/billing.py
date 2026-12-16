"""Normalize completed provider usage. No raw messages are persisted."""

import json
import math
import time
from datetime import datetime, timezone
from pathlib import Path

from .store import digest, label

CATALOG = json.loads(Path(__file__).with_name("prices.json").read_text())
CATEGORIES = ("uncached", "cached", "output", "writes")


def amount(x):
    if type(x) not in (int, float) or not math.isfinite(x) or not 0 <= x <= 1e14:
        raise ValueError("Expected a finite nonnegative amount")
    return x


def count(x):
    if type(x) is not int:
        raise ValueError("Expected whole tokens")
    return amount(x)


def normalize(provider, response):
    u = response.get("usageMetadata", response.get("usage", response))
    if provider in ("gemini", "vertex"):
        cache = count(u.get("cachedContentTokenCount", 0))
        tool = count(u.get("toolUsePromptTokenCount", 0))
        reasoning = count(u.get("thoughtsTokenCount", 0))
        values = [
            count(count(u["promptTokenCount"]) - cache) + tool,
            cache,
            count(u.get("candidatesTokenCount", 0)) + reasoning,
            0,
        ]
    elif provider == "claude":
        values = [
            u["input_tokens"],
            u.get("cache_read_input_tokens", 0),
            u["output_tokens"],
            u.get("cache_creation_input_tokens", 0),
        ]
        reasoning, tool = u.get("reasoning_tokens"), u.get("tool_tokens")
    elif provider in ("openai", "codex"):
        d = u.get("input_tokens_details") or u.get("prompt_tokens_details") or {}
        cache = count(d.get("cached_tokens", u.get("cached_input_tokens", 0)))
        writes = count(
            d.get("cache_write_tokens", u.get("cache_write_input_tokens", 0))
        )
        values = [
            count(u.get("input_tokens", u.get("prompt_tokens"))) - cache - writes,
            cache,
            u.get("output_tokens", u.get("completion_tokens")),
            writes,
        ]
        detail = (
            u.get("output_tokens_details") or u.get("completion_tokens_details") or {}
        )
        reasoning = detail.get("reasoning_tokens", u.get("reasoning_output_tokens"))
        tool = u.get("tool_tokens")
    else:
        values = [u[k] for k in CATEGORIES]
        reasoning, tool = u.get("reasoning"), u.get("tool")
    result = dict(zip(CATEGORIES, map(count, values)))
    if provider in ("vertex", "gemini"):
        if "thoughtsTokenCount" not in u:
            reasoning = None
        if "toolUsePromptTokenCount" not in u:
            tool = None
    if reasoning is not None:
        result["reasoning"] = count(reasoning)
        if reasoning > result["output"]:
            raise ValueError("Reasoning exceeds output")
    if tool is not None:
        result["tool"] = count(tool)
    return result


def price(settings, provider, model, tier, counts, asof):
    if provider == "claude":
        model = {
            "claude-haiku-4-5-20251001": "claude-haiku-4-5",
            "claude-sonnet-4-5-20250929": "claude-sonnet-4-5",
            "claude-opus-4-5-20251101": "claude-opus-4-5",
        }.get(model, model)
    rows = [
        x
        for x in CATALOG + settings["prices"]
        if (x["provider"], x["model"], x["tier"]) == (provider, model, tier)
        and x["updated"] <= asof
    ]
    if not rows:
        return {}
    entry = max(reversed(rows), key=lambda x: x["updated"])
    rates = entry["rates"]
    if len(rates) != 4 or not entry["source"]:
        raise ValueError("Invalid pricing entry")
    if tier == "standard" and entry in CATALOG:
        limit = {"openai": 272000, "vertex": 200000}.get(provider)
        if limit and sum(counts[k] for k in ("uncached", "cached", "writes")) > limit:
            return {}
    values = [counts[k] for k in CATEGORIES]
    if any(n and r is None for n, r in zip(values, rates)):
        return {}
    cost = sum(n * amount(r) for n, r in zip(values, rates) if n) / 1e6
    result = {"estimated": cost, "price_version": entry["updated"], "tier": tier}
    if rates[0] is not None:
        result["cache_delta"] = (
            (counts["cached"] + counts["writes"]) * amount(rates[0])
            - counts["cached"] * (rates[1] or 0)
            - counts["writes"] * (rates[3] or 0)
        ) / 1e6
        result["input_rate"] = rates[0]
    return result


def record(store, data, source="import", identity=None):
    if (
        data.get("demo")
        or data.get("simulated")
        or data.get("source") in ("demo", "synthetic", "simulated")
    ):
        raise ValueError("Demo and simulated usage cannot enter local history")
    provider = label(data["provider"]).lower()
    provider = {"anthropic": "claude", "codex": "openai", "google": "gemini"}.get(
        provider, provider
    )
    model = label(data.get("model") or data["modelVersion"])
    counts = normalize(provider, data)
    stamp = data.get("timestamp")
    ts = (
        datetime.fromisoformat(stamp.replace("Z", "+00:00")).timestamp()
        if stamp
        else time.time()
    )
    if (
        ts > time.time() + 300
        or ts < time.time() - 86400 * store.settings["retention_days"]
    ):
        raise ValueError("Outside retention window")
    tier = label(data.get("tier", "standard"))
    charges = price(
        store.settings,
        provider,
        model,
        tier,
        counts,
        datetime.fromtimestamp(ts, timezone.utc).date().isoformat(),
    )
    status = data.get("status", "unknown")
    if status not in ("success", "failed", "unknown", "completed", "incomplete"):
        status = "unknown"
    if status in ("completed", "incomplete"):
        status = "unknown"  # Completion alone is not a quality verdict.
    extras = sum(
        amount(data.get(k, 0))
        for k in (
            "optimization_usd",
            "summary_usd",
            "retry_usd",
            "auxiliary_usd",
            "storage_usd",
        )
    )
    if "estimated" in charges:
        charges["estimated"] += extras
    if "cache_billed_usd" in data and "uncached_equivalent_usd" in data:
        charges["supplied_cache_delta"] = amount(
            data["uncached_equivalent_usd"]
        ) - amount(data["cache_billed_usd"])
    if "billed_usd" in data:
        charges["billed"] = amount(data["billed_usd"]) + extras
    if "baseline_usd" in data and status == "success":
        total = charges.get("billed", charges.get("estimated"))
        if total is not None:
            charges["baseline"] = amount(data["baseline_usd"])
            charges["net"] = charges["baseline"] - total
    event = dict(
        ts=ts,
        provider=provider,
        model=model,
        method="provider",
        kind="usage",
        source=source,
        status=status,
        extras=extras,
        retries=count(data.get("retries", 0)),
        latency_ms=amount(data.get("latency_ms", 0)),
        **store.scope(data),
        **counts,
        **charges,
    )
    rid = identity or data.get("request_id") or data.get("id")
    key = digest(json.dumps([provider, rid])) if rid else None
    if source == "claude" and key:
        old = store.db.execute("SELECT body FROM events WHERE id=?", (key,)).fetchone()
        if old and json.loads(old[0])["output"] < event["output"]:
            with store.db:
                store.db.execute(
                    "UPDATE events SET body=?,ts=? WHERE id=?",
                    (json.dumps(event), ts, key),
                )
            return 1
    return store.add(event, key)


def collect(store, client, folder=None):
    """Read only completed message metadata. Skip repeated cumulative snapshots."""
    root = (
        Path(folder)
        if folder
        else Path.home()
        / (".codex/sessions" if client == "codex" else ".claude/projects")
    )
    if client not in ("codex", "claude") or not root.is_dir():
        raise ValueError("Select an existing Codex or Claude session folder")
    added = skipped = 0
    cutoff = time.time() - store.settings["retention_days"] * 86400
    for file in root.rglob("*.jsonl"):
        if file.is_symlink() or file.stat().st_mtime < cutoff:
            continue
        model, last, pending = None, {}, {}
        session = digest(file.name)[:16]
        with file.open(errors="replace") as stream:
            for idx, line in enumerate(stream):
                try:
                    row = json.loads(line)
                    stamp = row["timestamp"]
                    if client == "codex":
                        p = row.get("payload") or {}
                        if row.get("type") == "turn_context":
                            model = p.get("model")
                        if (
                            p.get("type") != "token_count"
                            and row.get("type") != "token_usage_record"
                        ):
                            continue
                        info = p.get("info") or {}
                        total = (
                            info.get("total_token_usage")
                            or p.get("thread_token_usage")
                            or {}
                        )
                        usage = info.get("last_token_usage") or p.get("usage")
                        if not usage and total:
                            usage = {
                                k: v - last.get(k, 0)
                                for k, v in total.items()
                                if type(v) is int
                            }
                        last = total or last
                        rid = json.dumps(total, sort_keys=True) if total else str(idx)
                        item = {
                            "provider": "openai",
                            "model": p.get("model") or model,
                            "usage": usage,
                        }
                    else:
                        if row.get("type") != "assistant":
                            continue
                        msg = row["message"]
                        rid = msg.get("id") or str(idx)
                        item = {
                            "provider": "claude",
                            "model": msg["model"],
                            "usage": msg["usage"],
                        }
                        if rid in pending and pending[rid]["usage"].get(
                            "output_tokens", 0
                        ) > msg["usage"].get("output_tokens", 0):
                            continue
                    if item["usage"] and item["model"]:
                        pending[rid] = dict(item, session=session, timestamp=stamp)
                except (ValueError, KeyError, TypeError, AttributeError):
                    skipped += 1
        for rid, item in pending.items():
            try:
                added += record(store, item, client, session + ":" + rid)
            except (ValueError, TypeError, KeyError, AttributeError):
                skipped += 1
    return {"added": added, "skipped": skipped}
