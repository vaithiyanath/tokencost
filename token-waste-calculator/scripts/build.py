"""Stage public Workers assets and the optional downloadable connector."""
import argparse
from pathlib import Path
from shutil import copyfile
from zipfile import ZIP_DEFLATED, ZipFile

ROOT = Path(__file__).resolve().parents[1]
ASSETS = (
    "index.html", "setup.html", "app.js", "pricing.js", "case-studies.js", "style.css",
    "live.js", "live.css", "logo.svg", "social-preview.png", "usage-template.csv",
)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=ROOT / "dist")
    parser.add_argument("--zip", type=Path, help="Optional Workers Direct Upload archive.")
    parser.add_argument("--scanner", type=Path, default=ROOT.parent / "token-dashboard" / "app.py")
    args = parser.parse_args()
    scanner = args.scanner.resolve()
    if not scanner.is_file():
        parser.error("The local scanner is missing. Pass --scanner /path/to/token-dashboard/app.py.")
    if args.zip and args.output.resolve() in args.zip.resolve().parents:
        parser.error("Write the release archive outside the public asset directory.")

    args.output.mkdir(parents=True, exist_ok=True)
    for asset in (*ASSETS, "_headers"):
        copyfile(ROOT / asset, args.output / asset)
    agent_name = "tokencost-agent.zip"
    with ZipFile(args.output / agent_name, "w", compression=ZIP_DEFLATED) as agent:
        for name in ("pyproject.toml", "INSTALLATION.md", "PRIVACY.md", "BENCHMARKS.md"):
            agent.write(ROOT.parent / name, name)
        for name in ("__init__.py", "__main__.py", "server.py", "adapters.py", "mcp.py",
                     "billing.py", "engine.py", "index.py", "store.py", "benchmark.py",
                     "fixtures.py", "prices.json"):
            agent.write(ROOT.parent / "tokencost" / name, "tokencost/" + name)
    connector_name = "local-usage-connector.zip"
    with ZipFile(args.output / connector_name, "w", compression=ZIP_DEFLATED) as connector:
        for asset in (*ASSETS, "local_usage.py"):
            connector.write(ROOT / asset, f"token-waste-calculator/{asset}")
        connector.write(args.output / agent_name, f"token-waste-calculator/{agent_name}")
        connector.write(scanner, "token-dashboard/app.py")
    if args.zip:
        args.zip.parent.mkdir(parents=True, exist_ok=True)
        with ZipFile(args.zip, "w", compression=ZIP_DEFLATED) as release:
            for asset in (*ASSETS, "_headers", connector_name, agent_name):
                release.write(args.output / asset, asset)
    print(f"Cloudflare assets staged at {args.output.resolve()}")


if __name__ == "__main__":
    main()
