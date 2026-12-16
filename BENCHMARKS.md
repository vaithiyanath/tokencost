# Offline benchmark

Use a new output directory. The default does not launch optional tools.

    tokencost benchmark --repeat 3 --out results-native
    tokencost benchmark --repeat 3 --out results-all --adapters

The checkout includes reports/benchmark.json, CSV and Markdown. The built-in
fixtures are synthetic. Every configuration sees the same UTF-8 input and
target symbol or evidence for each workload, with a SHA-256 snapshot. Three
repetitions, ten workloads, six configurations. There is no generation model
or provider cache. The offline harness never buys inference. Optional
executables need to be installed and their dependencies cached first.

To reproduce the recorded counts install tiktoken 0.14.0 in the agent Python
environment and point TIKTOKEN_CACHE_DIR to a local cache containing o200k_base.
The agent checks the vocabulary checksum and uses a local heuristic otherwise.
The benchmark does not download the encoding. Live agent token counts outside
the benchmark use a local size heuristic or supplied provider metadata.

## Results on macOS arm64, 16 December 2026

| Configuration | Input before | After | Reduction | Evidence checks | Active median ms |
|---|---:|---:|---:|---:|---:|
| Baseline | 60,600 | 60,600 | 0% | 30/30 | <0.01 |
| RTK 1.2.1 | 60,600 | 34,884 | 42.44% | 18/30 | 18.43 |
| Serena 2.1.0 | 60,600 | 42,216 | 30.34% | 27/30 | 2,100.91 |
| Headroom 0.45.0 | 60,600 | 24,708 | 59.23% | 27/30 | 1,184.65 |
| Routed combination | 60,600 | 6,192 | 89.78% | 12/30 | 1,982.21 |
| TokenCost adaptive | 60,600 | 9,969 | 83.55% | 30/30 | 10.29 |

Median here omits inapplicable passthroughs. Generated Markdown reports the
median across all trials. JSON includes both. External process startup,
cold Serena initialization and temporary project setup are included. Native
code runs in-process. Timings are not steady-state throughput comparisons.
TokenCost's slowest fixture was 19.371 ms including filtering and recovery
writes where applicable. The code path times AST extraction from a known
file, excluding walking and indexing the repository. Wall time for CLI startup
and dashboard rendering is separate.

RTK processed the four terminal workloads, Headroom processed JSON and
terminal workloads, and Serena processed code. Others passed through
unchanged. The combination routed code to Serena, JSON to Headroom and
logs to RTK then Headroom. Each row compares the original to the final
result once. Raw external candidates are evaluated without TokenCost's
runtime guard so failures remain visible. Optional adapter errors are skips.

The checks require exact target function snippets for five code tasks,
JSON structural equivalence for inventory and literal evidence for four
incident fixtures. RTK lost required lines on all four incident fixtures.
Serena failed the exact bug-fix snippet check. Headroom's JSON did not meet
full equivalence. See tests for the independent production fallback checks.
One lost marker does not necessarily imply a failed real task.

Highly repetitive logs and a known target symbol favor reduction. No requests
were sent to a model. Input numbers exclude prompts, output, tool-call wrappers
and retrieval retries. The 40–60% input target was exceeded on this mix alone.
The 100 ms simple-filter target held here. The 30–50% net API cost target,
full task accuracy, test pass rate, task completion and provider costs are
unmeasured. Blank report fields mean unknown. No subscription claim follows.

For future approved live evaluation, freeze the commit, task, acceptance suite,
model and cache conditions. Alternate control and optimized order. Capture
actual API counts, billed charges, failures, retrieval, retries and auxiliary
work per completed task. Compare the same successful tasks and report rejected
runs separately. No automatic live benchmark is included.
