"""Small, read-only stdio MCP surface. No shell, paths or configuration writes."""

import json
import sqlite3
import sys

from .engine import process

TOOLS = [
    {
        "name": "tokencost_analyze",
        "description": "Estimate compression of non-sensitive tool output. No provider calls.",
        "inputSchema": {
            "type": "object",
            "properties": {"text": {"type": "string", "maxLength": 200000}},
            "required": ["text"],
            "additionalProperties": False,
        },
    },
    {
        "name": "tokencost_optimize",
        "description": "Compact tool results under local recovery policy. Never send instructions or secrets.",
        "inputSchema": {
            "type": "object",
            "properties": {"text": {"type": "string", "maxLength": 200000}},
            "required": ["text"],
            "additionalProperties": False,
        },
    },
    {
        "name": "tokencost_restore",
        "description": "Retrieve a previously saved tool result by its recovery ID.",
        "inputSchema": {
            "type": "object",
            "properties": {"hash": {"type": "string"}},
            "required": ["hash"],
            "additionalProperties": False,
        },
    },
]


def handle(store, req):
    name = req["method"]
    args = req.get("params", {})
    if name == "initialize":
        versions = ("2024-11-05", "2025-03-26", "2025-06-18", "2025-11-25")
        return {
            "protocolVersion": args.get("protocolVersion")
            if args.get("protocolVersion") in versions
            else versions[2],
            "capabilities": {"tools": {}},
            "serverInfo": {"name": "tokencost", "version": "0.1.0"},
        }
    if name == "ping":
        return {}
    if name == "tools/list":
        return {"tools": TOOLS}
    if name != "tools/call":
        raise KeyError(name)
    tool = args["name"]
    arguments = args["arguments"]
    if tool == "tokencost_restore":
        if not store.settings["originals"]:
            raise ValueError("Recovery disabled")
        text = store.restore(arguments["hash"])
    elif tool in ("tokencost_analyze", "tokencost_optimize"):
        raw = arguments["text"]
        if not isinstance(raw, str) or len(raw) > 200000:
            raise ValueError("Invalid text")
        save = tool == "tokencost_optimize"
        out, meta = process(store, raw, {}, save=save)
        text = json.dumps(meta) if not save else out
        if save and out != raw and "recovery" in meta:
            text += "\nRecovery ID: " + meta["recovery"]
    else:
        raise KeyError(tool)
    return {"content": [{"type": "text", "text": text}]}


def serve(store):
    for line in sys.stdin:
        response = {"jsonrpc": "2.0", "id": None}
        try:
            req = json.loads(line)
            if "id" not in req:
                continue
            response["id"] = req["id"]
            response["result"] = handle(store, req)
        except (
            KeyError,
            ValueError,
            OSError,
            TypeError,
            AttributeError,
            RuntimeError,
            sqlite3.Error,
        ):
            response["error"] = {
                "code": -32602,
                "message": "Unsupported request or unavailable content",
            }
        print(json.dumps(response), flush=True)
