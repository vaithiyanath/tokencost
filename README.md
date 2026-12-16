# TokenCost

**FinOps for AI & LLM Workloads**

[Production site](https://cost.tokencost.workers.dev/) · [Public source](https://github.com/vaithiyanath/tokencost) · [Vaithiyanathan Sriram](https://www.linkedin.com/in/vaithiyanathan-sriram/)

## Live Optimization preview

The new [local agent](INSTALLATION.md) works with Python 3.9+ from the
repository root. The previous calculator and scanner commands still run
from token-waste-calculator. Use a private directory for report exports.

    python3 -m tokencost init
    python3 -m tokencost doctor
    python3 -m tokencost benchmark --out local-results
    python3 -m tokencost report > report.json

Open the Live Optimization panel to import report.json. For authenticated
polling configure an exact allowed origin, then use start, pair and stop.
Do not publish report files. See [architecture](ARCHITECTURE.md),
[privacy](PRIVACY.md), [benchmarks](BENCHMARKS.md), [roadmap](ROADMAP.md)
and [changes](CHANGELOG.md). The previous calculator pricing remains intact.

### Additional local checks from the repository root

    python3 -m unittest discover -s tests
    TEST_LOOPBACK=1 python3 -m unittest discover -s tests
    node tests/dashboard.cjs

The last check requires jsdom 26 on NODE_PATH, Node 20+ and a free port
8878. It uses disposable state and real HTTP with a simulated DOM.
The Python CLI has no required online installation for source use.
The separate optional CLI registration examples are in INSTALLATION.md.

## Problem and solution

Provider usage reports show consumption. Engineering and FinOps teams still need a repeatable way to compare workflows, isolate optimization opportunities, and forecast the cost of similar work. TokenCost compares two token profiles for a single model. It keeps illustrative forecasts, provider-measured usage comparisons, and tool-reported context reductions explicitly labeled.

The public dashboard starts with an illustrative demo. Visitors can replace it with manual counts, CSV, provider response JSON, or data from their own local connector.

## Architecture

```mermaid
flowchart LR
  CF[Cloudflare Workers Static Assets] -->|HTML CSS JavaScript| Browser
  Files[Manual counts or local CSV and JSON] --> Browser
  Logs[Codex and Claude Code session logs] --> Connector[Local Python connector]
  Vertex[Vertex inference metadata logs] -->|User-signed-in gcloud| Connector
  Tools[RTK and Headroom local reports] --> Connector
  Connector -->|Aggregate totals via loopback| Browser
  Browser --> Normalize[Normalize token classes]
  Normalize --> Rates[Apply model rate catalog or custom rates]
  Rates --> Analysis[Compare runs and tool scenarios]
  Analysis --> Forecast[Project cost at a specified volume]
```

Cloudflare serves static assets. There is no deployed Worker function, database, authentication service, or API proxy in this release. The optional companion is a Python standard-library HTTP server bound to `127.0.0.1`. It serves a local copy of the same dashboard. An explicitly authorized HTTPS site can request aggregate totals from it. TokenCost uses `gcloud logging read` for Vertex only after visitors select that source and project.

## Stack and features

- Semantic HTML, CSS and browser JavaScript, with light and dark dashboard themes.
- OpenAI, Anthropic Claude, and Gemini on Vertex AI response JSON import, plus manual entry and a usage CSV template.
- Pre-install scenarios and post-install comparisons. Local usage can populate both sides, with matching-model and non-overlapping-window checks when both periods come from the connector.
- Per-model pricing catalog, adjustable rates, a token breakdown, usage bars, and monthly baseline, optimized, and savings projections.
- RTK, Headroom, and Serena scenario cards. Recorded RTK and Headroom totals come from available local reports. Serena comparisons use user-supplied bytes or estimated tokens.
- Production delivery through Cloudflare Workers Static Assets. Open Graph tags and an included 1200 × 630 image are served as static assets.

## Local development

Run these commands from the `token-waste-calculator` directory in this repository or the Scripts workspace. Python 3.9 or later is recommended.

```sh
python3 -B local_usage.py
```

Open `http://127.0.0.1:8877/`. The connector reuses `../token-dashboard/app.py`, which parses local Codex and Claude Code sessions. Users can also extract the downloadable connector bundle, which includes the parser at that relative path.

For a provider-free static preview, build the staged files and serve them locally.

```sh
python3 scripts/build.py
python3 -m http.server 8876 --bind 127.0.0.1 --directory dist
```

For HTTPS-hosted access, pass the exact trusted website origin.

```sh
python3 -B local_usage.py --website-origin https://cost.tokencost.workers.dev
```

A compatible browser may ask for loopback or local network access. The hosted application offers the local dashboard as a fallback. Do not pass an origin you do not trust.

## Calculations and pricing maintenance

- Each run groups tokens into uncached input, cached input reads, output, and cache writes. OpenAI cached counts are subtracted from reported total input. Claude reports uncached input, reads, and writes separately. Gemini reasoning contributes to output and tool-use prompt tokens contribute to uncached input.
- Estimated API cost is the sum of each token count multiplied by its matching USD rate per million, divided by one million. A used category without a rate suppresses the cost estimate while preserving token results.
- Savings equal baseline minus optimized. The percentage divides that difference by the baseline. A zero baseline has no valid percentage.
- A pre-install scenario reduces uncached input by the selected percentage. Tool scenarios apply their affected share times their assumed reduction to the uncached baseline. Tool estimates can overlap. TokenCost does not add the three tool estimates.
- The input cache-read ratio is cached input divided by cached plus uncached input. Cache writes are excluded from this ratio and priced separately. Cost-contribution bars divide each category's modeled cost by that run's total cost.
- Insights distinguish baseline observations from suggested experiments. A cache-read ratio of 60% or a cost contribution of 25% triggers the relevant rule. These thresholds guide investigation, not a diagnosis of waste.
- Usage-window forecasts divide each run’s modeled cost by its actual elapsed days, then multiply by 30, 90, or 365. Task-based forecasts multiply comparable-run amounts by the entered monthly volume. Recorded-tool forecasts extrapolate the trailing 30-day pace. No forecast infers a time window from an imported file.
- Update `pricing.js` from the linked official provider sources. Record the verification date in `pricingReviewedOn` and keep the array order documented in that file. The table discloses known context thresholds and cache tiers. The dashboard requires explicit selection of the standard reference tier because aggregate usage cannot reveal the tier of each request. Users supply cache-write rates separately and can retain custom rates when switching models. Only documented model aliases are recognized.

## Privacy and security

Uploaded files are parsed in browser memory, with format and size checks. TokenCost uses no cookies, client storage, analytics, or usage uploads. The browser does not transmit provider credentials. Prefer uploading usage-only JSON. Prompts and responses in a complete API payload are unnecessary.

The local connector listens only on loopback, verifies the Host header, and permits hosted requests from one explicitly configured HTTPS origin. Its usage and tool routes require the connector request header and return only aggregate counts, model identifiers, and limited status information. Connector responses are marked no-store. Vertex requests use the visitor’s installed, authenticated Google Cloud CLI. The static page restricts outbound script connections to the loopback connector. Cloudflare still handles ordinary requests for public website assets.

## Deployment

1. Build with `python3 scripts/build.py --zip /path/to/tokencost.zip`.
2. Review `dist/` or the ZIP. The configured Worker name is `cost`; use the correct Cloudflare account and confirm the production target before uploading.
3. After approval, upload the ZIP to the existing Worker through Cloudflare’s static asset workflow, or use `npx wrangler deploy --config wrangler.jsonc` with Wrangler authenticated. Use `wrangler deploy --dry-run` for packaging validation when Wrangler is installed.
4. Verify `/`, the setup guide, public social image, connector download, and the hosted connector authorization flow. Recheck the canonical and social image URLs if the domain changes.

The project can also be served by another static host using the `dist/` contents. Its metadata uses the canonical production domain above.

## Testing and limitations

Run `python3 tests/check.py`. It checks the Python connector and runs browser-logic checks using Node.js or JavaScriptCore on macOS. Run browser checks separately for the demo, imports, keyboard navigation, theme controls, narrow screens, and hosted loopback access.

The local logs reflect activity recorded on that device. Vertex requires inference metadata logging and permission to read the selected project. Provider export and log schemas may change. Usage differences need comparable tasks and date ranges, and tool reports do not establish what was billed. Discounts, model tiers, long context, cache retention, storage, tool charges, and subscription fees may change the amount charged. Serena has no connected cumulative savings ledger.

## Publishing a case study

Keep `verifiedCaseStudies` in `case-studies.js` empty until you have evidence you can share publicly. Each entry needs `workload`, `provider`, `model`, `tools` (an array of names), `baselineTokens`, `optimizedTokens`, `baselineCost`, `optimizedCost`, `validation`, and `methodology`. Costs are comparable API-equivalent estimates in USD. Describe how you kept the task, quality criteria, and workload comparable. The section is hidden unless a complete record is provided. Do not include private inputs, prompts, or credentials in a public case study.

Designed and developed by Vaithiyanathan Sriram.
