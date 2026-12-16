"""Dependency-free source, release, connector, and calculation checks."""
from datetime import timedelta
from html.parser import HTMLParser
import importlib.util
import json
from pathlib import Path
import re
import shutil
import struct
import subprocess
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import patch
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]


class Markup(HTMLParser):
    def __init__(self):
        super().__init__()
        self.ids = []
        self.elements = []

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        self.elements.append((tag, attrs))
        if "id" in attrs:
            self.ids.append(attrs["id"])


def check_source():
    main = Markup()
    main.feed((ROOT / "index.html").read_text())
    assert len(main.ids) == len(set(main.ids))
    js = (ROOT / "app.js").read_text()
    assert set(re.findall(r'document.querySelector\("#([\w-]+)"\)', js)) <= set(main.ids)
    tags = dict((attrs["property"], attrs["content"]) for tag, attrs in main.elements
                if tag == "meta" and "property" in attrs)
    assert tags["og:image"].endswith("/social-preview.png")
    for tag, attrs in main.elements:
        if tag == "a" and attrs.get("href", "").startswith("#"):
            assert attrs["href"][1:] in main.ids
    assert not re.search(r"localStorage|sessionStorage|indexedDB|sendBeacon", js)
    assert struct.unpack(">II", (ROOT / "social-preview.png").read_bytes()[16:24]) == (1200, 630)
    for path in ROOT.glob("*.py"):
        compile(path.read_text(), str(path), "exec")
    for path in (ROOT / "scripts").glob("*.py"):
        compile(path.read_text(), str(path), "exec")


def check_connector():
    spec = importlib.util.spec_from_file_location("local_usage", ROOT / "local_usage.py")
    app = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(app)
    assert app.read_usage_query("source=Codex&hours=24")["source"] == ["Codex"]
    for invalid in ("source=Codex&source=Claude", "source=Codex&path=../../x",
                    "source=Codex&hours=24&start=2026-12-12", "source=Codex&bad"):
        try:
            app.read_usage_query(invalid)
        except ValueError:
            pass
        else:
            raise AssertionError("Accepted a malformed usage query")
    start, end = app.usage_window({"hours": ["custom"], "start": ["2026-12-10T10:00:00+05:30"],
                                    "end": ["2026-12-10T11:00:00+05:30"]})
    rows = [[point.isoformat(), "Codex", "model", 1, 2, 3, 4] for point in
            (start - timedelta(seconds=1), start, end - timedelta(seconds=1), end)]
    assert app.summarize(rows, "Codex", start, end) == [{"model": "model", "counts": [2, 4, 8, 6]}]
    with patch.object(app.subprocess, "run", return_value=SimpleNamespace(stdout=json.dumps([]))) as run:
        assert app.vertex_rows("demo-project", start, end) == []
        assert start.isoformat() in run.call_args.args[0][3] and end.isoformat() in run.call_args.args[0][3]
    with patch.object(app, "read_report", side_effect=FileNotFoundError):
        assert app.tool_savings() == {"rtk": None, "headroom": None}

    log = {
        "timestamp": start.isoformat(), "insertId": "same-log-id",
        "resource": {"labels": {"model_user_id": "gemini-2.5-pro"}},
        "jsonPayload": {"generateContentDetails": {"usageMetadata": {
            "promptTokenCount": 100, "cachedContentTokenCount": 40,
            "toolUsePromptTokenCount": 7, "candidatesTokenCount": 12, "thoughtsTokenCount": 4,
        }}},
    }
    with patch.object(app.subprocess, "run", return_value=SimpleNamespace(stdout=json.dumps([log, log]))):
        assert app.summarize(app.vertex_rows("demo-project", start, end), app.SOURCES[2], start, end) == [
            {"model": "gemini-2.5-pro", "counts": [67, 40, 16, 0]}
        ]
    with patch.object(app.subprocess, "run", side_effect=FileNotFoundError):
        try:
            app.vertex_rows("demo-project", start, end)
        except ValueError as error:
            assert "Install the Google Cloud CLI" in str(error)
        else:
            raise AssertionError("Missing gcloud did not return actionable guidance")

    with TemporaryDirectory() as name:
        root = Path(name)
        codex = root / "codex"
        claude = root / "claude"
        for source in ("Codex", "Claude Code"):
            try:
                app.read_session_usage(source, codex, claude)
            except ValueError as error:
                assert "session directory" in str(error) and name not in str(error)
            else:
                raise AssertionError("Missing session directory should return guidance")
        (codex / "sessions").mkdir(parents=True)
        (codex / "archived_sessions").mkdir()
        (claude / "projects").mkdir(parents=True)
        timestamp = start.isoformat()
        counts = {"input_tokens": 100, "cached_input_tokens": 40,
                  "cache_write_input_tokens": 15, "output_tokens": 10}
        first = {"type": "token_usage_record", "timestamp": timestamp, "payload": {
            "model": "gpt-6.2-sol", "usage": counts, "thread_token_usage": counts,
        }}
        duplicate = {"type": "event_msg", "timestamp": timestamp, "payload": {
            "type": "token_count", "info": {"total_token_usage": counts, "last_token_usage": counts},
        }}
        second = {"type": "token_usage_record", "timestamp": timestamp, "payload": {
            "model": "gpt-6-luna", "usage": {"input_tokens": 7, "output_tokens": 1},
        }}
        fixture = "\n".join(map(json.dumps, [first, duplicate, second, second]))
        for folder in ("sessions", "archived_sessions"):
            (codex / folder / "fixture.jsonl").write_text(fixture, encoding="utf-8")
        assert app.summarize(app.read_session_usage("Codex", codex, claude)["rows"], "Codex", start, end) == [
            {"model": "gpt-6-luna", "counts": [7, 0, 1, 0]},
            {"model": "gpt-6.2-sol", "counts": [45, 40, 10, 15]},
        ]
        def claude_message(output):
            return {"type": "assistant", "timestamp": timestamp, "message": {
                "id": "same-message", "model": "claude-sonnet-4-6", "usage": {
                    "input_tokens": 50, "cache_read_input_tokens": 30,
                    "cache_creation_input_tokens": 20, "output_tokens": output,
                },
            }}
        (claude / "projects" / "fixture.jsonl").write_text(
            "\n".join(map(json.dumps, [claude_message(1), claude_message(12), claude_message(12)])), encoding="utf-8"
        )
        assert app.summarize(app.read_session_usage("Claude Code", codex, claude)["rows"], "Claude Code", start, end) == [
            {"model": "claude-sonnet-4-6", "counts": [50, 30, 12, 20]}
        ]


def check_release(temporary):
    dist = temporary / "dist"
    archive = temporary / "release.zip"
    subprocess.run([sys.executable, str(ROOT / "scripts/build.py"), "--output", str(dist),
                    "--zip", str(archive)], check=True)
    with ZipFile(archive) as release:
        assert release.testzip() is None
        assert {"live.js", "live.css", "tokencost-agent.zip"} <= set(release.namelist())
        assert {"pricing.js", "case-studies.js", "social-preview.png"} <= set(release.namelist())
        assert not any(name.endswith(".py") for name in release.namelist())
    with ZipFile(dist / "tokencost-agent.zip") as agent:
        assert agent.testzip() is None
        assert "tokencost/prices.json" in agent.namelist()
        assert all(name.endswith((".py", ".toml", ".md", "prices.json")) for name in agent.namelist())
    with ZipFile(dist / "local-usage-connector.zip") as connector:
        assert connector.testzip() is None
        assert set(connector.namelist()) >= {"token-dashboard/app.py", "token-waste-calculator/local_usage.py"}


def main():
    check_source()
    check_connector()
    with TemporaryDirectory() as directory:
        temporary = Path(directory)
        check_release(temporary)
        jsc = Path("/System/Library/Frameworks/JavaScriptCore.framework/Versions/A/Helpers/jsc")
        runtime = shutil.which("node") or (str(jsc) if jsc.exists() else None)
        if runtime is None:
            raise SystemExit("Install Node.js or run on macOS to check browser calculations.")
        script = temporary / "calculations.js"
        parts = [ROOT / "tests/browser-stub.js", ROOT / "pricing.js", ROOT / "case-studies.js",
                 ROOT / "app.js", ROOT / "tests/calculations.js"]
        script.write_text("\n".join(part.read_text() for part in parts), encoding="utf-8")
        subprocess.run([runtime, str(script)], check=True)
    print("Markup, social image, connector, release archive, and browser calculations verified.")


if __name__ == "__main__":
    main()
