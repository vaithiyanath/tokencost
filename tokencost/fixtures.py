"""Synthetic snapshots. Checks cover context evidence, not generated answers."""

import json


def cases():
    functions = [
        (
            "repository exploration",
            "entry",
            "def entry():\n    return registry.lookup('catalog')",
        ),
        ("code explanation", "invoice", "def invoice(count):\n    return count * 17"),
        (
            "bug fixing",
            "divide",
            "def divide(x, n):\n    return x / n  # zero raises ZeroDivisionError",
        ),
        (
            "code refactoring",
            "dedup",
            "def dedup(items):\n    return list(dict.fromkeys(items))",
        ),
        ("unit test generation", "valid", "def valid(x):\n    return 3 <= x < 81"),
    ]
    filler = [f"def region_{i}(count):\n    return count * {i + 1}" for i in range(90)]
    source = "\n\n".join(filler[:45] + [f[2] for f in functions] + filler[45:]) + "\n"
    for task, symbol, body in functions:
        yield task, "code", source, symbol, [body]
    data = [
        {
            "disk": f"disk-{i}",
            "region": "zone-" + str(i % 8),
            "active": i != 67,
            "owner": "team",
        }
        for i in range(150)
    ]
    yield "large JSON", "json", json.dumps(data, indent=6), None, ["disk-67", "false"]
    noise = "INFO waiting for next event\n" * 180
    for task, kind, markers in [
        (
            "Kubernetes troubleshooting",
            "kubernetes",
            [
                "Warning FailedScheduling pod/web node busy",
                "CrashLoopBackOff web",
                "OOMKilled 12:03:22",
            ],
        ),
        (
            "Terraform plan review",
            "terraform",
            [
                "# db.primary must be replaced",
                "-/+ db.primary",
                "depends_on = [net.a]",
                "Plan: 1 to add, 0 to change, 1 to destroy.",
            ],
        ),
        (
            "CI failure",
            "ci",
            [
                "[Pipeline] stage test failed",
                "$ pytest unit",
                "Traceback (most recent call last):",
                "  File src/a.py:53",
                "ERROR missing key",
                "exit code 1",
            ],
        ),
        (
            "application log analysis",
            "log",
            [
                "2026-01-01T00:01:00Z ERROR payment timeout",
                "WARN retry 3",
                "request=abc-123",
            ],
        ),
    ]:
        yield task, kind, noise + "\n".join(markers) + "\n" + noise, None, markers
