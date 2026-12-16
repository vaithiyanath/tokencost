import json
import os
import subprocess
import sys
import tempfile
import threading
import unittest
from datetime import datetime, timezone
from unittest.mock import patch
from urllib.error import HTTPError, URLError
from urllib.request import ProxyHandler, Request, build_opener

from tokencost import billing, engine, server
from tokencost.benchmark import benchmark
from tokencost.store import Store


class Services(unittest.TestCase):
    def setUp(self):
        home = tempfile.TemporaryDirectory()
        self.addCleanup(home.cleanup)
        env = patch.dict(os.environ, TOKENCOST_HOME=home.name)
        env.start()
        self.addCleanup(env.stop)
        self.db = Store()
        self.addCleanup(self.db.db.close)

    def test_real_stdio(self):
        def packet(i, method, **params):
            return (
                json.dumps(
                    {"id": i, "method": method, "jsonrpc": "2.0", "params": params}
                )
                + "\n"
            )

        raw = (
            packet(1, "initialize", protocolVersion="2025-03-26")
            + packet(2, "tools/list")
            + packet(
                3, "tools/call", name="tokencost_optimize", arguments={"text": "test"}
            )
        )
        output = subprocess.check_output(
            [sys.executable, "-m", "tokencost", "mcp"], text=True, input=raw
        )
        a, b, c = [json.loads(row)["result"] for row in output.splitlines()]
        self.assertEqual(a["protocolVersion"], "2025-03-26")
        self.assertEqual(len(b["tools"]), 3)
        self.assertEqual(c["content"][0]["text"], "test")

    def test_retention(self):
        self.db.add({"ts": 1, "kind": "optimization"})
        self.db.save_original("sample")
        self.db.db.execute("UPDATE originals SET ts=1")
        self.db.prune()
        self.assertFalse(self.db.events())
        self.assertFalse(self.db.db.execute("SELECT * FROM originals").fetchall())

    def test_scan(self):
        ts = datetime.now(timezone.utc).isoformat()
        usage = {
            "input_tokens": 80,
            "cached_input_tokens": 30,
            "output_tokens": 40,
            "reasoning_output_tokens": 15,
        }
        codex = [
            {"timestamp": ts, "type": "turn_context", "payload": {"model": "sample"}},
            {
                "timestamp": ts,
                "type": "event_msg",
                "payload": {
                    "type": "token_count",
                    "info": {"last_token_usage": usage, "total_token_usage": usage},
                },
            },
        ]
        file = self.db.root / "session.jsonl"
        file.write_text("\n".join(json.dumps(row) for row in codex + [codex[-1]]))
        self.assertEqual(billing.collect(self.db, "codex", file.parent)["added"], 1)
        self.assertEqual(billing.collect(self.db, "codex", file.parent)["added"], 0)
        file.write_text(
            json.dumps(
                {
                    "timestamp": ts,
                    "type": "assistant",
                    "message": {
                        "id": "id",
                        "model": "test",
                        "usage": {
                            "input_tokens": 10,
                            "cache_creation_input_tokens": 7,
                            "output_tokens": 2,
                        },
                        "content": "PRIVATE",
                    },
                }
            )
        )
        self.assertEqual(billing.collect(self.db, "claude", file.parent)["added"], 1)
        rows = self.db.events()
        self.assertEqual(rows[0]["uncached"], 50)
        self.assertEqual(rows[1]["writes"], 7)
        self.assertNotIn("PRIVATE", str(rows))

    def test_cost_edges(self):
        data = {
            "provider": "vertex",
            "model": "gemini-2.5-pro",
            "usageMetadata": {"promptTokenCount": 200001},
        }
        billing.record(self.db, data)
        self.assertNotIn("estimated", self.db.events()[0])
        billing.record(
            self.db,
            dict(
                data,
                billed_usd=0.4,
                retry_usd=0.15,
                optimization_usd=0.1,
                summary_usd=0.05,
                storage_usd=0.05,
                auxiliary_usd=0.05,
                baseline_usd=1,
                status="success",
            ),
        )
        self.assertAlmostEqual(self.db.events()[-1]["net"], 0.2)

    def test_adapter_fallback(self):
        text = "ERROR resource missing\n" + "INFO progress\n" * 200
        options = {"kind": "log", "adapter": "rtk", "store_original": True}
        for kwargs in [{"return_value": "missing"}, {"side_effect": TimeoutError}]:
            with patch("tokencost.engine.external", **kwargs):
                self.assertEqual(engine.process(self.db, text, options)[0], text)

    def test_instructions(self):
        messages = [
            {"role": "system", "content": "keep me" * 100},
            {"role": "assistant", "content": "A" * 1000},
            {"role": "user", "content": "please retain" * 150},
            {"role": "tool", "content": "Hi"},
            {"role": "user", "content": "done"},
        ]
        text = json.dumps(messages)
        result, _ = engine.process(
            self.db,
            text,
            {"kind": "conversation", "mode": "aggressive", "store_original": True},
        )
        self.assertEqual(json.loads(result)[::2], messages[::2])

    def test_bench(self):
        path = self.db.root / "reports"
        summary = benchmark(self.db, path, 2, False)
        self.assertEqual(summary["rows"][1]["skipped"], 20)
        self.assertEqual(summary["rows"][-1]["passed"], 20)
        self.assertEqual(len(list(path.iterdir())), 3)
        self.assertFalse(self.db.events())

    def test_origin(self):
        self.db.settings["origins"] = ["https://allowed.test/path"]
        with self.assertRaises(ValueError):
            server.server(self.db, 0)

    @unittest.skipUnless(
        os.getenv("TEST_LOOPBACK"), "enable TEST_LOOPBACK for network tests"
    )
    def test_loopback(self):
        self.db.settings["origins"] = ["https://allowed.test"]
        _output, meta = engine.process(
            self.db, "INFO waiting\n" * 300, {"store_original": True}
        )
        key = (self.db.root / "key").read_text().strip()
        client = build_opener(ProxyHandler({}))

        def get(origin, token):
            request = Request(
                url, headers={"Authorization": "Bearer " + token, "Origin": origin}
            )
            return client.open(request, timeout=2)

        port = 0
        for i in range(2):
            with server.server(self.db, port) as http:
                port = http.server_port
                url = f"http://127.0.0.1:{port}/report"
                thread = threading.Thread(target=http.serve_forever, daemon=True)
                thread.start()
                try:
                    for domain, token in [
                        ("https://allowed.test", "wrong"),
                        ("https://wrong.test", key),
                    ]:
                        with self.assertRaises(HTTPError) as error:
                            get(domain, token)
                        self.assertEqual(error.exception.code, 403)
                    with get("https://allowed.test", key) as response:
                        self.assertEqual(
                            response.headers["Access-Control-Allow-Origin"],
                            "https://allowed.test",
                        )
                        raw = response.read().decode()
                        self.assertNotIn(meta["hash"], raw)
                        self.assertNotIn("waiting", raw)
                        self.assertNotIn(key, raw)
                finally:
                    http.shutdown()
                    thread.join()
            with self.assertRaises(URLError):
                get("https://allowed.test", key)

    def test_reject_demo(self):
        with self.assertRaises(ValueError):
            billing.record(
                self.db,
                {
                    "provider": "openai",
                    "model": "sample",
                    "demo": True,
                    "input_tokens": 1,
                    "output_tokens": 1,
                },
            )

    def test_pipeline_recovery(self):
        (self.db.root / "settings.json").write_text('{"originals":"false"}')
        raw = b"original\noutput\x00"
        result = subprocess.run(
            [sys.executable, "-m", "tokencost", "optimize"],
            input=raw,
            capture_output=True,
            check=True,
        )
        self.assertEqual(result.stdout, raw)

    def test_incremental_claude(self):
        ts = datetime.now(timezone.utc).isoformat()
        for n in [1, 3, 2]:
            billing.record(
                self.db,
                {
                    "provider": "claude",
                    "model": "test",
                    "timestamp": ts,
                    "input_tokens": 2,
                    "output_tokens": n,
                },
                source="claude",
                identity="once",
            )
        self.assertEqual([e["output"] for e in self.db.events()], [3])
