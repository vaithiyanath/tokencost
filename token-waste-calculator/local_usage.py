"""Serve the calculator and read token counts using local sessions or gcloud."""
import argparse
from datetime import date, datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import math
import os
from pathlib import Path
import re
import subprocess
import sys
from urllib.parse import parse_qs, urlsplit

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT.parent / "token-dashboard"))
from app import scan

ASSETS = {
    "/live.js": ("live.js", "text/javascript; charset=utf-8"),
    "/live.css": ("live.css", "text/css; charset=utf-8"),
    "/tokencost-agent.zip": ("tokencost-agent.zip", "application/zip"),
    "/": ("index.html", "text/html; charset=utf-8"),
    "/setup.html": ("setup.html", "text/html; charset=utf-8"),
    "/style.css": ("style.css", "text/css; charset=utf-8"),
    "/app.js": ("app.js", "text/javascript; charset=utf-8"),
    "/pricing.js": ("pricing.js", "text/javascript; charset=utf-8"),
    "/case-studies.js": ("case-studies.js", "text/javascript; charset=utf-8"),
    "/logo.svg": ("logo.svg", "image/svg+xml"),
    "/social-preview.png": ("social-preview.png", "image/png"),
    "/usage-template.csv": ("usage-template.csv", "text/csv; charset=utf-8"),
}
SOURCES = ("Codex", "Claude Code", "Gemini on Vertex AI")
VERTEX_LIMIT = 5000
LOCAL_DATA_PATHS = {"/local-usage", "/tool-savings"}


def read_usage_query(raw):
    if len(raw) > 1024:
        raise ValueError("Usage query is too long.")
    try:
        query = parse_qs(raw, max_num_fields=5, strict_parsing=True, keep_blank_values=True)
    except ValueError as error:
        raise ValueError("Invalid usage query.") from error
    if any(key not in {"source", "hours", "project", "start", "end"} or
           len(values) != 1 for key, values in query.items()):
        raise ValueError("Usage query contains an unsupported or repeated field.")
    if query.get("hours") != ["custom"] and ({"start", "end"} & query.keys()):
        raise ValueError("Choose a custom period to use start and end times.")
    return query


def read_report(command):
    result = subprocess.run(command, capture_output=True, text=True, check=True, timeout=8)
    return json.loads(result.stdout)


def report_count(value):
    if type(value) is not int or value < 0:
        raise ValueError("Invalid savings count.")
    return value


def tool_savings():
    today = date.today()
    cutoff = today - timedelta(days=29)
    reports = {}
    try:
        daily = read_report(["rtk", "gain", "--daily", "--format", "json"])["daily"]
        recent = [day for day in daily if cutoff <= date.fromisoformat(day["date"]) <= today]
        reports["rtk"] = {
            "tokens": sum(report_count(day["saved_tokens"]) for day in recent),
            "events": sum(report_count(day["commands"]) for day in recent),
        }
    except (OSError, subprocess.SubprocessError, KeyError, TypeError, ValueError):
        reports["rtk"] = None
    try:
        window = read_report(["headroom", "savings", "--json", "--days", "30"])["windows"]["last_30_days"]
        cost = window["cost_usd"]
        if type(cost) not in (int, float) or not math.isfinite(cost) or cost < 0:
            raise ValueError("Invalid savings cost.")
        reports["headroom"] = {
            "tokens": report_count(window["tokens_saved"]),
            "events": report_count(window["calls"]),
            "cost": cost,
        }
    except (OSError, subprocess.SubprocessError, KeyError, TypeError, ValueError):
        reports["headroom"] = None
    return reports


def vertex_rows(project, start, end):
    log_filter = (
        'log_id("aiplatform.googleapis.com/inference_request") '
        'AND resource.labels.publisher="google" '
        'AND jsonPayload.generateContentDetails.usageMetadata.promptTokenCount:*'
    )
    log_filter += f' AND timestamp >= "{start.isoformat()}" AND timestamp < "{end.isoformat()}"'
    try:
        result = subprocess.run(
            ["gcloud", "logging", "read", log_filter, "--project", project,
             "--limit", str(VERTEX_LIMIT),
             "--format=json(timestamp,insertId,logName,resource.labels.model_user_id,jsonPayload.generateContentDetails.usageMetadata)",
             "--quiet"],
            capture_output=True, text=True, check=True, timeout=30,
        )
    except FileNotFoundError as error:
        raise ValueError("Install the Google Cloud CLI, then run gcloud auth login.") from error
    except subprocess.SubprocessError as error:
        raise ValueError("Could not read Vertex logs. Check gcloud sign-in and project log access.") from error
    try:
        logs = json.loads(result.stdout)
        if not isinstance(logs, list):
            raise ValueError
    except ValueError as error:
        raise ValueError("Vertex usage returned an unexpected response. Check that inference metadata logging is enabled.") from error
    if len(logs) >= VERTEX_LIMIT:
        raise ValueError("The selected period reaches the Vertex log query limit. Choose a shorter period.")
    rows = []
    seen = set()
    for log in logs:
        try:
            usage = log["jsonPayload"]["generateContentDetails"]["usageMetadata"]
            model = log["resource"]["labels"]["model_user_id"]
            timestamp = log["timestamp"]
            if not isinstance(model, str) or not model or not isinstance(usage, dict):
                raise ValueError
            if not isinstance(timestamp, str) or "promptTokenCount" not in usage:
                raise ValueError
            datetime.fromisoformat(timestamp.replace("Z", "+00:00"))
        except (KeyError, TypeError, ValueError) as error:
            raise ValueError("A Vertex log is missing required usage fields. Check the project’s inference metadata logging.") from error
        if isinstance(log.get("insertId"), str) and log["insertId"]:
            identity = (str(log.get("logName", "")), timestamp, log["insertId"])
            if identity in seen:
                continue
            seen.add(identity)

        def count(key):
            value = usage.get(key, 0)
            if type(value) is not int or value < 0:
                raise ValueError("Vertex logs contain an invalid token count.")
            return value

        cached = count("cachedContentTokenCount")
        prompt = count("promptTokenCount")
        if cached > prompt:
            raise ValueError("Vertex logs contain cached counts larger than prompt counts.")
        rows.append([
            timestamp, SOURCES[2], model,
            prompt - cached + count("toolUsePromptTokenCount"), cached, 0,
            count("candidatesTokenCount") + count("thoughtsTokenCount"),
        ])
    return rows


def usage_window(query):
    period = query.get("hours", ["24"])[0]
    if period in {"1", "24", "168"}:
        end = datetime.now(timezone.utc)
        return end - timedelta(hours=int(period)), end
    if period != "custom":
        raise ValueError("Choose a supported time window.")
    try:
        start, end = (datetime.fromisoformat(query[key][0].replace("Z", "+00:00"))
                      for key in ("start", "end"))
        if start.tzinfo is None or end.tzinfo is None or start >= end:
            raise ValueError
        return start.astimezone(timezone.utc), end.astimezone(timezone.utc)
    except (KeyError, OverflowError, ValueError) as error:
        raise ValueError("Enter a start date and time before the end.") from error


def summarize(rows, source, start, end):
    totals = {}
    for timestamp, row_source, model, uncached, cached, written, output in rows:
        if row_source != source:
            continue
        if not isinstance(model, str):
            model = "Unknown model"
        date = datetime.fromisoformat(timestamp.replace("Z", "+00:00"))
        if date.tzinfo is None or not start <= date < end:
            continue
        counts = totals.setdefault(model, [0, 0, 0, 0])
        for index, value in enumerate((uncached, cached, output, written)):
            counts[index] += value
    return [{"model": model, "counts": counts} for model, counts in sorted(totals.items())]


def read_session_usage(source, codex_home, claude_home):
    folders = {
        "Codex": (codex_home / "sessions", codex_home / "archived_sessions"),
        "Claude Code": (claude_home / "projects",),
    }
    if not any(folder.is_dir() for folder in folders[source]):
        raise ValueError(f"No local {source} session directory found. Run a session on this device or check the configured log directory.")
    return scan(codex_home, claude_home, selected_source=source)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8877)
    parser.add_argument("--website-origin", help="Allow this exact HTTPS website to read local usage totals.")
    args = parser.parse_args()
    if args.website_origin:
        try:
            site = urlsplit(args.website_origin)
            origin = f"https://{site.hostname}" + (f":{site.port}" if site.port not in (None, 443) else "")
            if site.scheme != "https" or not re.fullmatch(r"[a-z0-9.-]+", site.hostname or "") or (
                site.username or site.password or site.path not in ("", "/") or site.query or site.fragment
            ):
                raise ValueError
        except ValueError:
            parser.error("--website-origin must be an HTTPS website origin without a page path.")
    else:
        origin = None
    codex_home = Path(os.environ.get("CODEX_HOME", "~/.codex")).expanduser()
    claude_home = Path(os.environ.get("CLAUDE_CONFIG_DIR", "~/.claude")).expanduser()

    class Handler(BaseHTTPRequestHandler):
        def trusted_host(self):
            port = self.server.server_port
            return self.headers.get("Host") in {f"127.0.0.1:{port}", f"localhost:{port}"}

        def authorized_website(self):
            return origin is not None and self.headers.get("Origin") == origin

        def cors_headers(self):
            self.send_header("Access-Control-Allow-Origin", origin)
            self.send_header("Vary", "Origin")

        def respond(self, data, content_type, status=200, cors=False):
            self.send_response(status)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            if cors:
                self.cors_headers()
            self.end_headers()
            self.wfile.write(data)

        def log_message(self, *_):
            # Keep local provider selections and project IDs out of request logs.
            pass

        def do_OPTIONS(self):
            if not (self.trusted_host() and self.authorized_website() and
                    urlsplit(self.path).path in LOCAL_DATA_PATHS and
                    self.headers.get("Access-Control-Request-Method") == "GET" and
                    self.headers.get("Access-Control-Request-Headers", "").lower().strip() == "x-local-calculator"):
                self.send_error(403)
                return
            self.send_response(204)
            self.cors_headers()
            self.send_header("Access-Control-Allow-Methods", "GET")
            self.send_header("Access-Control-Allow-Headers", "X-Local-Calculator")
            if self.headers.get("Access-Control-Request-Private-Network") == "true":
                self.send_header("Access-Control-Allow-Private-Network", "true")
            self.send_header("Cache-Control", "no-store")
            self.end_headers()

        def do_GET(self):
            if not self.trusted_host():
                self.send_error(403)
                return
            request = urlsplit(self.path)
            if request.path in ASSETS:
                filename, content_type = ASSETS[request.path]
                data = (ROOT / filename).read_bytes()
                if filename == "index.html":
                    data = data.replace(b"connect-src http://127.0.0.1:8877", b"connect-src 'self'")
                    data = data.replace(b'id="local-usage"', b'id="local-usage" data-local')
                    data = data.replace(b'id="local-usage-link"', b'id="local-usage-link" hidden')
                if filename == "setup.html":
                    data = data.replace(b'id="download-connector"', b'id="download-connector" hidden')
                self.respond(data, content_type)
            elif request.path in LOCAL_DATA_PATHS:
                browser_origin = self.headers.get("Origin")
                same_origin = (browser_origin in (None, "http://" + self.headers["Host"]) and
                               self.headers.get("Sec-Fetch-Site") in (None, "same-origin"))
                cors = self.authorized_website()
                if self.headers.get("X-Local-Calculator") != "1" or not (same_origin or cors):
                    self.send_error(403)
                    return
                if request.path == "/tool-savings":
                    if request.query:
                        self.respond(b'{"error":"Unexpected tool savings query."}', "application/json", 400, cors)
                    else:
                        self.respond(json.dumps(tool_savings()).encode(), "application/json", cors=cors)
                    return
                try:
                    query = read_usage_query(request.query)
                    source = query.get("source", [""])[0]
                    project = query.get("project", [""])[0]
                    if source not in SOURCES:
                        raise ValueError("Choose a supported provider.")
                    start, end = usage_window(query)
                    if source == SOURCES[2]:
                        if not re.fullmatch(r"[a-z][a-z0-9-]{4,28}[a-z0-9]", project):
                            raise ValueError("Enter your Google Cloud project ID.")
                        rows = vertex_rows(project, start, end)
                        errors = []
                    else:
                        local = read_session_usage(source, codex_home, claude_home)
                        rows = local["rows"]
                        errors = [error for error in local["errors"] if error.startswith(source + ":")]
                    models = summarize(rows, source, start, end)
                    payload = {"models": models, "partial": bool(errors)}
                    if not models and not errors:
                        payload["notice"] = (
                            "No Gemini usage was recorded in this project and period. Check inference metadata logging and the date range."
                            if source == SOURCES[2] else
                            f"No {source} token usage was found in this period. Try a wider range or confirm session logging is available."
                        )
                    status = 200
                except ValueError as error:
                    payload, status = {"error": str(error)}, 400
                self.respond(json.dumps(payload).encode(), "application/json", status, cors=cors)
            else:
                self.send_error(404)

    with ThreadingHTTPServer(("127.0.0.1", args.port), Handler) as server:
        print(f"Token calculator at http://127.0.0.1:{server.server_port}/", flush=True)
        if origin:
            print(f"Allowing local usage requests from {origin}", flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    main()
