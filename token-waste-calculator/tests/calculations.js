"use strict";

function assert(condition, message) {
  if (!condition) throw new Error(message);
}
function assertThrows(callback, message) {
  let threw = false;
  try { callback(); } catch (error) { threw = true; }
  assert(threw, message);
}

assert(demoMode && results.innerHTML.includes("9,200") && results.innerHTML.includes("$0.0196"), "Demo KPIs");
assert(forecastResult.textContent.includes("$53.20") && forecastResult.textContent.includes("$33.60"), "Monthly modeled costs");
assert(results.innerHTML.includes("Cache writes"), "Token breakdown");
exitDemo();
assert(!demoMode && values("baseline")[0] === null && values("optimized")[0] === null, "Demo counts cannot become measured data");

const example = compareRuns([18000, 6000, 2000, 0], [9000, 6000, 1800, 0], [2, 0.2, 8, null]);
assert(example.saved === 9200 && Math.abs(example.baselineCost - example.optimizedCost - 0.0196) < 1e-10, "Demo token and cost math");
assert(compareRuns([0, 0, 0, 0], [1, 0, 0, 0], [1, null, null, null]).percent === null, "Zero baseline");
assert(compareRuns([1, 0, 0, 1], [0, 0, 0, 0], [1, null, null, null]).baselineCost === null, "Missing used cache-write price");
assert(compareRuns([1, 0, 0, 0], [0, 0, 0, 0], [0, null, null, null]).baselineCost === 0, "Free rate");
assert(estimateRun([10000, 100, 20, 40], 20).join() === "8000,100,20,40", "Estimate preserves other categories");
assert(estimateToolSavings(10000, 30, 50) === 1500, "Tool scenario");
assert(estimateToolSavings(10000, 0, 100) === 0, "Uncovered context cannot save tokens");

const csv = "run,uncached_input,cached_input,output\r\nbaseline,10,1,2\r\noptimized,8,1,2";
assert(parseUsageCsv(csv).get("optimized").join() === "8,1,2", "Valid CSV");
assertThrows(() => parseUsageCsv(csv.replace("optimized", "baseline")), "Duplicate CSV row");
assertThrows(() => parseUsageCsv(csv.replace("8,1,2", "-8,1,2")), "Negative CSV count");
assertThrows(() => parseUsageCsv(csv.split("\r\n").slice(0, 2).join("\n")), "Missing optimized CSV row");
assert(parseProviderFile('{"usage":{"input_tokens":100,"input_tokens_details":{"cached_tokens":20,"cache_write_tokens":10},"output_tokens":15}}', "openai").totals.join() === "70,20,15,10", "OpenAI cache normalization");
assert(parseProviderFile('[{"input_tokens":70,"cache_read_input_tokens":20,"cache_creation_input_tokens":10,"output_tokens":15},{"input_tokens":20,"output_tokens":5}]', "claude").totals.join() === "90,20,20,10", "Claude batch normalization");
assert(parseProviderFile('{"usageMetadata":{"promptTokenCount":100,"cachedContentTokenCount":20,"toolUsePromptTokenCount":7,"candidatesTokenCount":15,"thoughtsTokenCount":4}}', "vertex").totals.join() === "87,20,19,0", "Vertex reasoning and tools");
assertThrows(() => parseProviderFile('{"input_tokens":1,"input_tokens_details":{"cached_tokens":2},"output_tokens":1}', "openai"), "Invalid cached count");
assertThrows(() => parseProviderFile('[{"model":"a","input_tokens":1,"output_tokens":1},{"model":"b","input_tokens":1,"output_tokens":1}]', "openai"), "Reject mixed model reports");
assert(lookupPricing("openai", "gpt-6.2-sol").rates.join() === "2,0.1,10,2.5", "Published pricing snapshot");
assert(lookupPricing("openai", "codex-auto-review") === null, "No guessed rates");
assert(document.querySelector("#case-studies").hidden, "No unverified case studies displayed");
assert(!completeCaseStudy({workload: "Missing evidence"}), "Incomplete case study must stay hidden");
assert(completeCaseStudy({workload: "Fixture", provider: "Provider", model: "Test model",
  validation: "Fixture quality check", methodology: "Fixture comparison method", tools: ["Test tool"],
  baselineTokens: 100, optimizedTokens: 70, baselineCost: 1, optimizedCost: 0.7
}), "Complete test-only case study schema");
assert(lookupPricing("openai", "gpt-6.2-sol-20260101") === null, "No guessed snapshot mapping");
assert(lookupPricing("claude", "claude-opus-4-5-20251101").rates[0] === 5, "Documented snapshot mapping");
assert(cacheReadRatio([40, 60, 50, 900]) === 0.6, "Cache writes excluded from input cache-read ratio");
assert(cacheReadRatio([0, 0, 10, 100]) === null, "Cache-read ratio with zero denominator");
const priced = compareRuns([500, 50, 11, 18], [550, 50, 12, 20], [2, 0.1, 10, 2.5]);
assert(total(priced.baselineCategories) === priced.baselineCost && total(priced.optimizedCategories) === priced.optimizedCost, "Cost contributions sum to both totals");
assert(priced.saved < 0 && priced.optimizedCost > priced.baselineCost, "Observed increases retain their sign");
const hourly = {start: 0, end: 3600000};
assert(dailyValue(0.25, hourly) === 6 && dailyValue(6, null) === null, "Use actual duration rather than assuming one day");
assert(windowsOverlap(hourly, {start: 3599999, end: 5000000}), "Overlap rejected");
assert(!windowsOverlap(hourly, {start: 3600000, end: 5000000}), "Adjacent time periods do not overlap");
assert(optimizationInsights([40, 60, 0, 0], null).length === 1, "Missing pricing still permits supported cache insight");
assert(optimizationInsights([50, 0, 1, 0], [0, 0, 1, 0]).some(([text]) => text.includes("Output")), "Output-cost advice only when supported");
assertThrows(() => parseProviderFile("[]", "openai"), "Empty provider data");
assertThrows(() => parseProviderFile("{invalid json", "claude"), "Malformed provider JSON");
assertThrows(() => parseProviderFile("{}", "unknown"), "Unsupported provider");
assert(compareRuns([1e12, 0, 0, 0], [0, 0, 0, 0], [2, null, null, null]).baselineCost === 2e6, "Large supported counts");
applyModelRates("openai", "gpt-6.2-sol");
assert(values("rate")[0] === null, "No silent short-context pricing");
referencePricingButton.click();
assert(values("rate")[0] === 2 && values("rate")[3] === null, "Explicit tier approval and manual cache-write pricing");
manualPricing = true;
fillCounts("rate", [7, 0.1, 10, 4]);
applyModelRates("openai", "gpt-6-luna");
assert(values("rate")[0] === 7 && values("rate")[3] === 4, "Preserve manual rates");
if (typeof print === "function") print("Calculator, forecast, privacy-state, and import checks passed.");
else console.log("Calculator, forecast, privacy-state, and import checks passed.");
