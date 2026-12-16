"""Explicit authenticated loopback synchronization. Never serve raw content."""

import hmac
import json
import os
import shutil
import subprocess
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, ProxyHandler, Request, build_opener

from .billing import collect
from .store import Store

PORT = 8878
TOOLS = ("codex", "claude", "gemini", "rtk", "serena", "headroom", "tokensaver", "git")


def doctor():
    return {name: bool(shutil.which(name)) for name in TOOLS}


def snapshot(store):
    store.prune()
    rows = store.events()
    for row in rows:
        row.pop("hash", None)
        row.pop("recovery", None)
    saved = store.db.execute("SELECT body FROM state WHERE name='benchmark'").fetchone()
    return {
        "version": 1,
        "events": rows,
        "tools": doctor(),
        "mode": store.settings["mode"],
        "collection": store.settings["collect"],
        "benchmark": json.loads(saved[0]) if saved else None,
    }


def server(store, port=PORT):
    origins = set(store.settings["origins"])
    if not all(name in ("claude", "codex") for name in store.settings["collect"]):
        raise ValueError("Unknown collection source")
    for origin in origins:
        url = urlsplit(origin)
        if (
            not url.hostname
            or url.username
            or url.password
            or origin != url.scheme + "://" + url.netloc
            or not (
                url.scheme == "https"
                or (url.scheme == "http" and url.hostname in ("localhost", "127.0.0.1"))
            )
        ):
            raise ValueError("Specify exact HTTPS or local origins")
    secret = (store.root / "key").read_text().strip()
    if len(secret) < 32:
        raise ValueError("Pairing key missing")

    class API(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def allowed(self):
            return self.headers.get(
                "Host"
            ) == f"127.0.0.1:{self.server.server_port}" and (
                "Origin" not in self.headers or self.headers["Origin"] in origins
            )

        def reply(self, code, data):
            payload = json.dumps(data, allow_nan=False).encode()
            self.send_response(code)
            self.send_header("Content-Type", "application/json")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Length", str(len(payload)))
            if self.allowed() and "Origin" in self.headers:
                self.send_header("Access-Control-Allow-Origin", self.headers["Origin"])
                self.send_header("Vary", "Origin")
                self.send_header("Access-Control-Allow-Methods", "GET")
                self.send_header("Access-Control-Allow-Headers", "Authorization")
            self.end_headers()
            self.wfile.write(payload)

        def do_OPTIONS(self):
            self.reply(200 if self.allowed() and self.path == "/report" else 403, {})

        def auth(self):
            return self.allowed() and hmac.compare_digest(
                self.headers.get("Authorization", "").encode(),
                ("Bearer " + secret).encode(),
            )

        def do_GET(self):
            if not self.auth():
                return self.reply(403, {})
            if self.path == "/status" and "Origin" not in self.headers:
                return self.reply(200, {"running": True, "version": 1})
            if self.path != "/report":
                return self.reply(404, {})
            db = Store()
            try:
                payload = snapshot(db)
                payload["readers"] = getattr(self.server, "readers", {})
                self.reply(200, payload)
            finally:
                db.db.close()

        def do_POST(self):
            if self.path != "/stop" or not self.auth() or "Origin" in self.headers:
                return self.reply(403, {})
            self.reply(200, {"stopped": True})
            threading.Thread(target=self.server.shutdown, daemon=True).start()

    return ThreadingHTTPServer(("127.0.0.1", port), API)


def run(store):
    with server(store) as http:
        http.readers = {}
        stop = threading.Event()

        def watch():
            while not stop.is_set():
                db = Store()
                try:
                    for name in db.settings["collect"]:
                        try:
                            result = collect(db, name)
                            http.readers[name] = (
                                "read complete" if not result["skipped"] else "partial"
                            )
                        except (OSError, ValueError):
                            http.readers[name] = "unavailable"
                finally:
                    db.db.close()
                stop.wait(60)

        if store.settings["collect"]:
            threading.Thread(target=watch, daemon=True).start()
        try:
            http.serve_forever()
        finally:
            stop.set()


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


def control(store, action):
    def call(route):
        key = (store.root / "key").read_text().strip()
        req = Request(
            f"http://127.0.0.1:{PORT}/" + route,
            headers={"Authorization": "Bearer " + key},
            method="POST" if route == "stop" else "GET",
        )
        with build_opener(ProxyHandler({}), NoRedirect).open(req, timeout=2) as res:
            return json.load(res)

    try:
        return call("stop" if action == "stop" else "status")
    except OSError:
        if action != "start":
            return {"running": False, "detail": "Not reachable with this key"}
    flags = (
        {"start_new_session": True}
        if os.name != "nt"
        else {
            "creationflags": subprocess.CREATE_NEW_PROCESS_GROUP
            | subprocess.DETACHED_PROCESS
        }
    )
    child = subprocess.Popen(
        [sys.executable, "-m", "tokencost", "serve"],
        cwd=str(Path(__file__).resolve().parent.parent),
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        **flags,
    )
    for _ in range(50):
        time.sleep(0.1)
        if child.poll() is not None:
            break
        try:
            return call("status")
        except OSError:
            pass
    raise ValueError(
        "Start failed. Check port 8878 and settings, or run tokencost serve"
    )
