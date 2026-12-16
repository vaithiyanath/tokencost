# Local optimization architecture

## Assessment, before implementation

The 20 tracked files at 5bd2809 include a static HTML/CSS dashboard and setup
guide, JavaScript calculator and pricing catalog, case-study placeholder, CSV
template, logo and social artwork with Swift generator, Python session scanner,
loopback connector, release builder, Wrangler configuration, headers, tests,
ignore rules and README. The existing Python, Node, markup, connector and ZIP
checks passed on macOS arm64. The separate TokenCost Final working copy has
additional dashboards, private-cloud tools, agent downloads and VIC-E reports.
Keep those local changes intact. Apply the new panel to both trees.

The scanner supplies separate uncached/read/write/output counts. The calculator
orders them uncached/read/output/write, estimates per million, suppresses missing
prices and compares matching runs. Preserve this interface and pricing.js.
RTK and Headroom provide aggregate reports, Serena has manual comparisons.
Those windows overlap and cannot establish marginal savings. The existing
8877 connector uses a custom request header and exact origin checks. It cannot
provide authenticated history. Keep its API compatible and isolate the new agent.

## Proposed boundaries

1. A local Python package accepts explicit CLI, stdio MCP and completed API usage
   events. A SQLite store holds numeric observations, labels, timestamps and
   fingerprints. Raw recovery for lossy transformations requires separate consent.
2. Independent filters produce candidates. A policy gate checks critical lines,
   overhead, reversibility and content type. One final transformation owns a
   reduction. Retrieval uses a Git-scoped index. Never rewrite an agent's prompt.
3. Cost normalization records versioned rate provenance and distinct provider,
   billed and local measurements. Avoided local context is a counterfactual,
   separate from provider cache discounts and invoices.
4. A second, opt-in authenticated loopback endpoint serves only sanitized metrics
   to an explicitly selected origin. No hosted database or cloud ingestion.
   The static dashboard also accepts offline reports. No browser secret storage.
5. Offline fixtures run independent strategies with identical inputs. Missing
   adapters produce skipped records. Report task evidence separately from
   context checks. No live inference by default.
6. Keep Workers static deployment via scripts/build.py with an explicit allowlist
   and downloadable local agent. No local state, original data or keys in builds.

## Implemented boundaries and limitations

The agent is separate from the optional 8877 scanner. store.py owns SQLite
retention, numeric event metadata, labels and opt-in recovery. billing.py
normalizes imports. The new scanner uses source-specific per-session IDs,
a turn model and cumulative-snapshot deduplication. It does not replace the
legacy scanner or include archived sessions by default. There is no outbound
provider adapter. server.py polls configured folders and serves GET /report.
Only local authenticated CLI clients without Origin can request shutdown.
The new panel reads one sanitized snapshot per poll or one offline file.

engine.py selects handling by risk and type, with byte limits, repetition
checks, minimum estimated gain and a processing-time penalty. Automatic
selection uses native filters. Third-party adapters are explicit subprocess
choices. Repeated blocks are detected by paragraph fingerprint. Identical
reads do not cause required content to disappear. Logs preserve counts and
first/last timestamps for adjacent repeats. Infra signals are regex-based.
Syntax checks cannot establish semantic equivalence of arbitrary tool text.

index.py caches Python outlines keyed by path, filesystem times and hash,
validates selected bytes and returns same-file dependencies. Serena handles
a temporary single-file project with the native extractor as fallback.
The optional MCP tools accept tool data rather than arbitrary commands or
filesystem paths. They are explicitly invoked by clients. Local cost events
use request-level metadata. Cost per successful task assumes one aggregate
record per task. Do not combine overlapping exports or cost scopes.

## Dependency review

The agent ZIP contains only project Python, catalog and documentation.
RTK is an optional process. Its editions have different licenses. Review
the installed edition before redistribution. Serena 2.1.0 reports
GPL-3.0-or-later. Headroom 0.45.0 reports Apache-2.0. tiktoken 0.14.0 is
MIT licensed. jsdom 26 is MIT licensed and used only in tests. No third-party
executables, models or vocabularies are shipped. VIC-E is outside this agent.
Its proprietary commercial terms continue to apply independently.

- https://github.com/rtk-ai/rtk/blob/develop/docs/guide/resources/editions.md
- https://github.com/oraios/serena
- https://github.com/headroomlabs-ai/headroom
- https://github.com/openai/tiktoken
- https://github.com/jsdom/jsdom
