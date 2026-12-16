"""Optional local executables. Fixed commands only, isolated from the user's profiles."""

import json
import os
import queue
import shutil
import subprocess
import tempfile
import threading
from pathlib import Path

ADAPTER_ERRORS = (
    OSError,
    ValueError,
    AttributeError,
    KeyError,
    RuntimeError,
    TypeError,
    IndexError,
    StopIteration,
    queue.Empty,
    subprocess.SubprocessError,
)


def exe(name):
    path = shutil.which(name)
    if not path:
        raise FileNotFoundError(name)
    return path


def environment(directory):
    env = {
        k: os.environ[k]
        for k in ("PATH", "SYSTEMROOT", "WINDIR", "LANG", "TMPDIR", "TEMP", "TMP")
        if k in os.environ
    }
    return dict(
        env,
        HOME=directory,
        USERPROFILE=directory,
        SERENA_HOME=directory + "/serena",
        XDG_CACHE_HOME=directory + "/cache",
        XDG_CONFIG_HOME=directory + "/config",
        XDG_DATA_HOME=directory + "/data",
        HEADROOM_OFFLINE="1",
        HEADROOM_TELEMETRY="off",
        DO_NOT_TRACK="1",
        HF_HUB_OFFLINE="1",
        PYTHONUTF8="1",
    )


HEADROOM = """
import json,sys
from headroom import compress,CompressConfig
message = dict(role='tool',tool_call_id='local',content=sys.stdin.read())
result = compress([message],config=CompressConfig(protect_recent=0,compress_system_messages=False))
print(json.dumps(result.messages[0]['content']))
"""


def external(name, text, kind="log"):
    if name == "rtk":
        cmd = [exe("rtk"), "log"]
        for label, filter_name in (("pytest", "pytest"), ("git log", "git-log")):
            if text.startswith(label + "\n"):
                cmd = [exe("rtk"), "pipe", "--filter", filter_name]
    elif name == "headroom":
        python = os.environ.get("TOKENCOST_HEADROOM_PYTHON") or Path(
            exe("headroom")
        ).resolve().with_name("python.exe" if os.name == "nt" else "python")
        cmd = [str(python), "-I", "-c", HEADROOM]
    else:
        raise ValueError("Unknown adapter")
    with tempfile.TemporaryDirectory() as tmp:
        proc = subprocess.run(
            cmd,
            input=text,
            encoding="utf8",
            capture_output=True,
            timeout=25,
            cwd=tmp,
            env=environment(tmp),
            check=True,
        )
        return json.loads(proc.stdout) if name == "headroom" else proc.stdout


def serena(text, symbol):
    # Serena indexes a disposable copy of the selected source, never the user's whole workspace.
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp) / "fixture"
        (root / ".serena").mkdir(parents=True)
        (root / ".serena/project.yml").write_text(
            "project_name: fixture\nlanguages: [python]\nlanguage_servers: [python]\n"
        )
        (root / "sample.py").write_text(text, encoding="utf8")
        cmd = [
            exe("serena"),
            "start-mcp-server",
            "--project",
            str(root),
            "--agent-interface",
            "tools",
            "--enable-web-dashboard",
            "false",
            "--open-web-dashboard",
            "false",
        ]
        env = environment(tmp)
        env.update(
            UV_OFFLINE="1",
            UV_CACHE_DIR=os.environ.get("UV_CACHE_DIR", str(Path.home() / ".cache/uv")),
            UV_PYTHON_INSTALL_DIR=str(Path.home() / ".local/share/uv/python"),
        )
        with subprocess.Popen(
            cmd,
            cwd=root,
            env=env,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            encoding="utf8",
        ) as proc:
            inbox = queue.Queue()

            def reader():
                for line in proc.stdout:
                    inbox.put(line)
                inbox.put(None)

            thread = threading.Thread(target=reader, daemon=True)
            thread.start()

            def rpc(method, params, idx=None):
                packet = {"jsonrpc": "2.0", "method": method, "params": params}
                if idx is not None:
                    packet["id"] = idx
                proc.stdin.write(json.dumps(packet) + "\n")
                proc.stdin.flush()
                if idx is None:
                    return
                while True:
                    line = inbox.get(timeout=35)
                    if line is None:
                        raise RuntimeError("Serena exited")
                    reply = json.loads(line)
                    if reply.get("id") == idx:
                        return reply["result"]

            try:
                rpc(
                    "initialize",
                    {
                        "protocolVersion": "2025-03-26",
                        "capabilities": {},
                        "clientInfo": {"name": "tokencost", "version": "0.1"},
                    },
                    1,
                )
                rpc("notifications/initialized", {})
                rpc("tools/call", {"name": "initial_instructions", "arguments": {}}, 2)
                result = rpc(
                    "tools/call",
                    {
                        "name": "find_symbol",
                        "arguments": {
                            "name_path_pattern": symbol,
                            "relative_path": "sample.py",
                            "include_body": True,
                        },
                    },
                    3,
                )
                return result["content"][0]["text"]
            finally:
                proc.stdin.close()
                try:
                    proc.wait(timeout=3)
                except subprocess.TimeoutExpired:
                    proc.kill()
                    proc.wait()
                thread.join(timeout=1)
