import json
import os
import tempfile
import unittest
from unittest.mock import patch

from tokencost.billing import normalize, record
from tokencost.store import Store


class Agent(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        env = patch.dict(os.environ, TOKENCOST_HOME=temp.name)
        env.start()
        self.addCleanup(env.stop)
        self.s = Store()
        self.addCleanup(self.s.db.close)

    def test_cost(self):
        data = {
            "provider": "openai",
            "model": "gpt-6.2-sol",
            "input_tokens": 1000,
            "output_tokens": 40,
            "input_tokens_details": {"cached_tokens": 500, "cache_write_tokens": 100},
            "output_tokens_details": {"reasoning_tokens": 25},
            "retry_usd": 0.01,
            "status": "success",
            "baseline_usd": 0.02,
            "id": "a",
            "messages": ["PRIVATE"],
        }
        self.assertEqual(record(self.s, data), 1)
        self.assertEqual(record(self.s, data), 0)
        (row,) = self.s.events()
        self.assertAlmostEqual(row["estimated"], 0.0115)
        self.assertAlmostEqual(row["net"], 0.0085)
        self.assertAlmostEqual(row["cache_delta"], 0.0009)
        self.assertNotIn("PRIVATE", str(row))
        self.assertEqual(row["output"], 40)
        with self.assertRaises(ValueError):
            record(self.s, dict(data, input_tokens=1))

    def test_provider(self):
        self.assertEqual(
            normalize(
                "gemini",
                {
                    "promptTokenCount": 10,
                    "candidatesTokenCount": 3,
                    "thoughtsTokenCount": 7,
                },
            )["output"],
            10,
        )
        self.assertEqual(
            normalize(
                "claude",
                {"input_tokens": 2, "cache_read_input_tokens": 8, "output_tokens": 1},
            )["uncached"],
            2,
        )
        record(
            self.s,
            {
                "provider": "other",
                "model": "test",
                "uncached": 1,
                "cached": 2,
                "output": 3,
                "writes": 4,
            },
        )
        self.assertNotIn("estimated", self.s.events()[0])

    def test_history(self):
        self.s.add({"method": "test"})
        self.s.prune(True)
        self.assertEqual(self.s.events(), [])

    def test_filters(self):
        from tokencost.engine import process

        text = "INFO running\n" * 200 + "ERROR src/a.py:32\nexit code 1\n"
        self.assertEqual(process(self.s, text, {})[0], text)
        out, row = process(self.s, text, {"store_original": True})
        self.assertIn("ERROR src/a.py:32", out)
        self.assertLess(len(out), len(text))
        self.assertEqual(self.s.restore(row["recovery"]), text)
        self.assertTrue(row["duplicate"])
        self.assertEqual(
            process(self.s, text, {"kind": "instructions", "store_original": True})[0],
            text,
        )
        self.assertEqual(
            process(self.s, text, {"cached": True, "store_original": True})[0], text
        )

    def test_protected(self):
        from tokencost.engine import process

        for term in (
            "OOMKilled",
            "CrashLoopBackOff",
            "FailedScheduling",
            "-/+ replace",
            "depends_on",
            "Traceback",
            "WARNING",
        ):
            raw = "INFO abc\n" * 100 + term + "\n" * 2
            self.assertIn(
                term,
                process(self.s, raw, {"kind": "terminal", "store_original": True})[0],
            )
        raw = "INFO password=example\n" * 200
        self.assertEqual(process(self.s, raw, {"store_original": True})[0], raw)
        self.assertNotIn("password", str(self.s.events()))

    def test_json(self):
        from tokencost.engine import process

        raw = json.dumps([{"a": "a   b", "b": 23}] * 80, indent=4)
        out, _ = process(self.s, raw, {})
        self.assertEqual(json.loads(out), json.loads(raw))
        self.assertLess(len(out), len(raw))

    def test_index(self):
        import subprocess

        from tokencost.index import context

        root = self.s.root / "repo"
        root.mkdir()
        subprocess.run(["git", "init", "-q", str(root)], check=True)
        (root / ".gitignore").write_text("hidden.py")
        for name in ("hidden.py", "credentials.py", ".env.py"):
            (root / name).write_text("private=True")
        src = root / "good.py"
        src.write_text("VALUE=4\ndef sum_it(x): return x+VALUE\ndef other(): pass\n")
        self.assertEqual(list(context(self.s, root)["files"]), ["good.py"])
        first = context(self.s, root, "sum_it")
        self.assertIn("VALUE=4", first["content"])
        self.assertNotIn("other", first["content"])
        self.assertTrue(context(self.s, root, "sum_it")["repeated"])
        src.write_text("def sum_it(x): return 24")
        self.assertTrue(context(self.s, root, "sum_it")["changed"])
        src.unlink()
        self.assertEqual(context(self.s, root)["removed"], ["good.py"])

    def test_prefix(self):
        from tokencost.engine import prefix

        a = [
            {"role": "system", "content": "Keep private"},
            {"role": "user", "content": "hello"},
        ]
        self.assertEqual(prefix(self.s, "openai", a)["stable_messages"], 0)
        a[1]["content"] = "Second"
        self.assertEqual(prefix(self.s, "openai", a)["stable_messages"], 1)
        self.assertNotIn(
            "Keep private", str(self.s.db.execute("SELECT * FROM state").fetchall())
        )

    def test_mcp(self):
        from tokencost.mcp import handle

        result = handle(
            self.s,
            {
                "method": "tools/call",
                "params": {"name": "tokencost_optimize", "arguments": {"text": "abc"}},
            },
        )
        self.assertEqual(result["content"][0]["text"], "abc")
