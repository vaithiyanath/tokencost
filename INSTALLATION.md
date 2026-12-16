# Run TokenCost locally

Python 3.9 or newer is required. Start in the checkout or extracted agent ZIP.
Core operations use only the standard library. Use a private user directory.
On Windows use py -3 instead of python3 and keep the profile on a user-only volume.

    python3 -m tokencost init
    python3 -m tokencost doctor
    python3 -m tokencost status

For the short command in an isolated environment on macOS or Linux, run

    python3 -m venv .venv
    .venv/bin/python -m pip install .
    source .venv/bin/activate
    tokencost init

On Windows use .venv\Scripts\python.exe and .venv\Scripts\tokencost.exe.
Installation may fetch build tools. The python3 -m form works directly offline.

## Record usage

    tokencost collect codex
    tokencost collect claude
    tokencost record --provider gemini --model my-deployment < completed-response.json
    tokencost report > report.json

Choose the applicable source. Codex reads ~/.codex/sessions. Claude reads
~/.claude/projects. Override with --folder DIR. Use the correct project and
repository labels or leave local for mixed folders. Each scanned filename
gets a pseudonymous session ID. The default session for other events is
default. Change settings for a distinct session. Avoid importing the same
usage through two sources. Replayed request IDs within the same provider
are ignored. Without stable IDs each import counts separately. For accurate
task metrics supply one aggregate per task with a unique request_id and
an explicit success or failed status. Never append the same retries twice.

Completed API JSON can include provider, model, timestamp (ISO with timezone),
project, repository, session, request_id, status, latency_ms, retries, tier
and the original usage or usageMetadata object. Arrays are accepted.
Use openai, claude, vertex or gemini. Custom providers supply uncached,
cached, output and writes as nonnegative integer counts. The optional
reasoning and tool fields are diagnostic subsets.

For an estimated net comparison supply baseline_usd for a comparable task.
billed_usd represents the supplied primary charge. Extra costs not already
in the primary counts or charge belong in retry_usd, summary_usd, storage_usd,
optimization_usd and auxiliary_usd. Omitted extras are assumed zero.
cache_billed_usd and uncached_equivalent_usd supply an independent cache
comparison. The dashboard does not verify invoices.

In settings.json, prices is an array of additional rows matching prices.json.
Supply the provider, exact model, tier, updated date, source, conditions and
four USD-per-million rates in uncached, cached, output, write order.
Use a separate tier for long context, audio, retention or contract rates.
Gemini direct requires configured rates. Vertex rates are separate.
The newest applicable version on the usage date wins. Reimport into a fresh
profile to reprice historical events. Catalog values are inherited snapshots,
not a current price guarantee.

## Connect the dashboard

Open Live Optimization in the local website. The extracted agent alone
does not contain a website. You can always select report.json offline.
For a browser preview from the full Git checkout run

    python3 token-waste-calculator/scripts/build.py
    python3 -m http.server 8080 --bind 127.0.0.1 --directory token-waste-calculator/dist

Open http://127.0.0.1:8080. Edit the private settings.json path printed by
init. Set origins to ["http://127.0.0.1:8080"] for this example. Optionally
set collect to ["codex"] or ["claude"] for a scan each minute. Both arrays
start empty. Use an exact origin, without a trailing slash. Restart after edits.

    tokencost start
    tokencost status
    tokencost pair
    tokencost stop

Run stop when finished. Paste the pairing key only into a trusted dashboard.
If blocked, check port 8878, the exact origin and the browser's local network
permission. Run tokencost serve in the foreground for diagnostics. An existing
8877 agent does not provide these endpoints. Keep exports outside dist.
For an entirely separate profile set TOKENCOST_HOME to a new private directory.

## Optimize and recover

    tokencost analyze --kind log --store-original < build.log
    tokencost optimize --kind log --store-original < build.log > filtered.log
    tokencost restore RECOVERY_ID > original.log
    tokencost optimize --kind json < inventory.json > compact.json
    tokencost context --root /path/to/git/repo
    tokencost context --root /path/to/git/repo ClassName.method
    tokencost prefix --provider openai < ordered-messages.json
    tokencost benchmark --out new-results

The analyzer reports a candidate without saving it. optimize writes content
to stdout and metrics including recovery ID to stderr. Redirection must use
different input and output paths. Pipe only trusted tool output. Keep original
command exit status in your shell and pass it with --exit-code for logging.
Use --kind terminal for Git, package managers, Docker or Helm, ci for Jenkins,
Actions and pytest, kubernetes for events, terraform for plans, markdown for
plain documentation. Unknown auto-detected content passes through.
--critical or --complexity complex forces conservative mode. --cached skips
transformation. Balanced is the default. --mode aggressive --store-original
allows explicit JSON --fields names and conversation excerpts from a message
array. Do not supply instructions or source code as logs. Indexing supports
Python definitions and same-file dependencies. Other supported extensions
receive a file map. Set excludes to file globs. Use a trusted Git root.

## Optional external tools

- RTK uses local stdin via --adapter rtk --kind log --store-original.
- Headroom uses --adapter headroom --kind log --store-original with an
  installed headroom package. Set TOKENCOST_HEADROOM_PYTHON if its executable
  is not next to the environment's Python. The subprocess sets offline mode.
- Serena uses context --serena with an installed Serena and its pre-cached
  offline Python language server. An unavailable dependency falls back to AST.
- Set originals true only if willing to store recoverable local context,
  including tool outputs processed through MCP. The default is false.
  Register only in clients you trust. Use the absolute installed CLI path.

    codex mcp add tokencost -- /absolute/path/to/tokencost mcp
    claude mcp add --scope local tokencost -- /absolute/path/to/tokencost mcp
    gemini mcp add tokencost /absolute/path/to/tokencost mcp

Registration enables explicit tools. It does not transparently intercept
traffic. Gemini CLI registration is untested. If doctor reports a missing
binary, check PATH from the launching client and restart it. Test with a
non-sensitive fixture first. A detected executable alone proves no savings.
