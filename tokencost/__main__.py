import argparse
import json
import os
import sys
from pathlib import Path

from . import billing, server
from .store import Store, init


def cli():
    parser = argparse.ArgumentParser(prog="tokencost")
    commands = parser.add_subparsers(dest="command", required=True)
    for name in (
        "init",
        "doctor",
        "start",
        "stop",
        "status",
        "serve",
        "report",
        "pair",
        "mcp",
    ):
        commands.add_parser(name)
    clear = commands.add_parser("clear")
    clear.add_argument("--yes", action="store_true", required=True)
    record = commands.add_parser("record")
    record.add_argument("--provider")
    record.add_argument("--model")
    scan = commands.add_parser("collect")
    scan.add_argument("client", choices=["codex", "claude"])
    scan.add_argument("--folder")
    for name in ("analyze", "optimize"):
        p = commands.add_parser(name)
        p.add_argument(
            "--kind",
            default="auto",
            choices=[
                "auto",
                "log",
                "terminal",
                "ci",
                "terraform",
                "kubernetes",
                "json",
                "markdown",
                "conversation",
                "code",
                "instructions",
            ],
        )
        p.add_argument("--mode", choices=["conservative", "balanced", "aggressive"])
        p.add_argument(
            "--adapter", choices=["native", "rtk", "headroom"], default="native"
        )
        p.add_argument("--store-original", action="store_true")
        p.add_argument("--cached", action="store_true")
        p.add_argument("--critical", action="store_true")
        p.add_argument("--complexity", choices=["simple", "complex"], default="simple")
        p.add_argument("--exit-code", type=int)
        p.add_argument("--fields", nargs="+")
    commands.add_parser("restore").add_argument("hash")
    prefix = commands.add_parser("prefix")
    prefix.add_argument("--provider", required=True)
    context = commands.add_parser("context")
    context.add_argument("symbol", nargs="?")
    context.add_argument("--root", default=".")
    context.add_argument("--serena", action="store_true")
    bm = commands.add_parser("benchmark")
    bm.add_argument("--out", default="reports")
    bm.add_argument("--repeat", default=3, type=int)
    bm.add_argument("--adapters", action="store_true")
    args = parser.parse_args()
    action = args.command
    if action == "init":
        return {"directory": str(init())}
    if action == "doctor":
        return server.doctor()
    try:
        store = Store()
    except Exception as exc:
        if action != "optimize":
            raise
        # A pipeline must still see all of its input on storage/config errors.
        import shutil

        shutil.copyfileobj(sys.stdin.buffer, sys.stdout.buffer)
        print("Original retained:", type(exc).__name__, file=sys.stderr)
        return
    if action == "pair":
        print((store.root / "key").read_text().strip())
    elif action == "serve":
        server.run(store)
    elif action in ("start", "stop", "status"):
        return server.control(store, action)
    elif action == "report":
        return server.snapshot(store)
    elif action == "clear":
        store.prune(True)
        return {"cleared": True}
    elif action == "record":
        data = json.load(sys.stdin)
        rows = data if isinstance(data, list) else [data]
        added = 0
        for row in rows:
            if args.provider:
                row["provider"] = args.provider
            if args.model:
                row["model"] = args.model
            added += billing.record(store, row)
        return {"added": added}
    elif action == "collect":
        return billing.collect(store, args.client, args.folder)
    elif action == "restore":
        sys.stdout.buffer.write(store.restore(args.hash).encode())
    elif action in ("optimize", "analyze"):
        from .engine import process

        raw = sys.stdin.buffer.read()
        try:
            output, meta = process(
                store, raw.decode(), vars(args), save=action == "optimize"
            )
        except Exception as exc:
            if action == "analyze":
                raise
            sys.stdout.buffer.write(raw)
            print("Original retained:", type(exc).__name__, file=sys.stderr)
            return
        if action == "analyze":
            return meta
        sys.stdout.buffer.write(output.encode())
        print(json.dumps(meta), file=sys.stderr)
    elif action == "prefix":
        from .engine import prefix

        return prefix(store, args.provider, json.load(sys.stdin))
    elif action == "context":
        from .index import context

        return context(store, Path(args.root), args.symbol, args.serena)
    elif action == "benchmark":
        from .benchmark import benchmark

        return benchmark(store, Path(args.out), args.repeat, args.adapters)
    elif action == "mcp":
        from .mcp import serve

        serve(store)


def main():
    if os.name != "nt":
        os.umask(0o077)
    try:
        result = cli()
        if result is not None:
            print(json.dumps(result, allow_nan=False))
    except (KeyError, ValueError, OSError, TypeError, AttributeError) as exc:
        print(
            "TokenCost:",
            str(exc) if isinstance(exc, ValueError) else type(exc).__name__,
            file=sys.stderr,
        )
        sys.exit(2)


if __name__ == "__main__":
    main()
