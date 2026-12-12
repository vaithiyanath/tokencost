"""Local usage dashboard for Codex and Claude Code."""
import argparse
from datetime import datetime
from http.server import BaseHTTPRequestHandler, HTTPServer
import json
from pathlib import Path
import subprocess
from urllib.parse import urlsplit


def records(path):
    try:
        with path.open(encoding="utf-8", errors="replace") as stream:
            for line in stream:
                try:
                    record = json.loads(line)
                except ValueError:
                    continue
                if isinstance(record, dict):
                    yield record
    except FileNotFoundError:
        return


def counts(usage, source):
    def number(key):
        value = usage.get(key)
        return value if type(value) is int and value >= 0 else 0

    inputs = number("input_tokens")
    output = number("output_tokens")
    if source == "Codex":
        cached = min(inputs, number("cached_input_tokens"))
        written = min(inputs - cached, number("cache_write_input_tokens"))
        return inputs - cached - written, cached, written, output
    return (
        inputs, number("cache_read_input_tokens"),
        number("cache_creation_input_tokens"), output,
    )


def entry(timestamp, source, model, usage):
    if not isinstance(timestamp, str) or not isinstance(usage, dict):
        return None
    try:
        datetime.fromisoformat(timestamp.replace("Z", "+00:00"))
    except ValueError:
        return None
    return [timestamp, source, model or "Unknown model", *counts(usage, source)]


def read_codex(path):
    model = None
    turn_models = {}
    cumulative = None
    seen = set()
    for record in records(path):
        payload = record.get("payload") or {}
        if not isinstance(payload, dict):
            continue
        kind = record.get("type")
        turn_id = payload.get("turn_id")
        turn_id = turn_id if isinstance(turn_id, str) else None
        if kind == "turn_context":
            model = payload.get("model")
            if turn_id:
                turn_models[turn_id] = model
            continue
        if kind == "token_usage_record":
            usage = payload.get("usage")
            total = payload.get("thread_token_usage")
        elif kind == "event_msg" and payload.get("type") == "token_count":
            info = payload.get("info") or {}
            if not isinstance(info, dict):
                continue
            total = info.get("total_token_usage")
            usage = info.get("last_token_usage")
            if not usage and isinstance(total, dict) and total:
                usage = {
                    key: max(0, value - (cumulative or {}).get(key, 0))
                    for key, value in total.items() if type(value) is int
                }
        else:
            continue
        # One request may appear both as a usage record and a token_count event.
        totals = {key: value for key, value in total.items() if type(value) is int} if isinstance(total, dict) else {}
        snapshot = tuple(sorted(totals.items())) if totals else None
        if snapshot in seen:
            continue
        row = entry(
            record.get("timestamp"), "Codex",
            payload.get("model") or turn_models.get(turn_id, model), usage,
        )
        if row and any(row[3:]):
            if snapshot is None:
                snapshot = ("timestamp", row[0], *row[3:])
                if snapshot in seen:
                    continue
            elif isinstance(total, dict):
                cumulative = totals
            seen.add(snapshot)
            yield row


def scan(codex_home, claude_home, selected_source=None):
    rows, errors = [], []
    folders = [
        ("Codex", codex_home / "sessions"),
        ("Codex", codex_home / "archived_sessions"),
        ("Claude Code", claude_home / "projects"),
    ]
    codex_files = set()
    claude_messages = {}
    for source, folder in folders:
        if selected_source and source != selected_source:
            continue
        for path in sorted(folder.rglob("*.jsonl")):
            try:
                if source == "Codex":
                    if path.name not in codex_files:
                        rows.extend(read_codex(path))
                        codex_files.add(path.name)
                    continue
                for record in records(path):
                    if record.get("type") != "assistant":
                        continue
                    message = record.get("message") or {}
                    if not isinstance(message, dict):
                        continue
                    row = entry(
                        record.get("timestamp"), source,
                        message.get("model"), message.get("usage"),
                    )
                    if row and any(row[3:]):
                        identity = message.get("id")
                        if isinstance(identity, str) and identity:
                            previous = claude_messages.get(identity)
                            if not previous or (row[6], sum(row[3:])) >= (previous[6], sum(previous[3:])):
                                claude_messages[identity] = row
                        else:
                            rows.append(row)
            except OSError as error:
                errors.append(f"{source}: {error.strerror or type(error).__name__}")
    rows.extend(claude_messages.values())
    return {"rows": rows, "errors": sorted(set(errors))}


def tool_evidence():
    folder = Path(__file__).resolve().parent
    measurements = json.loads((folder / "codex-tool-evidence.json").read_text(encoding="utf-8"))
    try:
        result = subprocess.run(
            ["rtk", "gain", "--project", "--format", "json"],
            cwd=folder.parent, capture_output=True, text=True, check=True, timeout=3,
        )
        summary = json.loads(result.stdout)["summary"]
        amount = summary["total_saved"]
        commands = summary["total_commands"]
        if any(type(value) is not int or value < 0 for value in (amount, commands)):
            raise ValueError("invalid RTK counters")
    except (OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError):
        return {"rows": measurements, "notice": "RTK workspace total is unavailable. Check RTK in the server shell."}
    measurements.insert(0, {
        "tool": "RTK", "amount": amount, "unit": "Estimated tokens",
        "note": f"Workspace shell-output total across {commands} tracked commands.",
        "kind": "Live total",
    })
    return {"rows": measurements, "notice": ""}


def main():
    import os

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--codex-home", type=Path,
                        default=Path(os.environ.get("CODEX_HOME", "~/.codex")).expanduser())
    parser.add_argument("--claude-home", type=Path,
                        default=Path(os.environ.get("CLAUDE_CONFIG_DIR", "~/.claude")).expanduser())
    args = parser.parse_args()
    page = Path(__file__).with_name("index.html").read_bytes()

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            port = self.server.server_port
            if self.headers.get("Host") not in {f"127.0.0.1:{port}", f"localhost:{port}"}:
                self.send_error(403)
                return
            path = urlsplit(self.path).path
            if path == "/":
                data, content_type = page, "text/html; charset=utf-8"
            elif path == "/usage":
                data = json.dumps(scan(args.codex_home.expanduser(), args.claude_home.expanduser())).encode()
                content_type = "application/json"
            elif path == "/tool-evidence":
                data = json.dumps(tool_evidence()).encode()
                content_type = "application/json"
            else:
                self.send_error(404)
                return
            self.send_response(200)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.end_headers()
            self.wfile.write(data)

    with HTTPServer(("127.0.0.1", args.port), Handler) as server:
        print(f"Token dashboard at http://127.0.0.1:{server.server_port}", flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    main()
