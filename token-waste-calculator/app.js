"use strict";

const total = (values) => values.reduce((sum, value) => sum + value, 0);
const tokenLabels = ["Uncached input", "Cached input reads", "Output", "Cache writes"];

function costComponents(counts, rates) {
  if (counts.some((count, index) => count === null || (count > 0 && rates[index] === null))) return null;
  return counts.map((count, index) => count * (rates[index] ?? 0) / 1_000_000);
}

function cacheReadRatio(counts) {
  const readInput = counts[0] + counts[1];
  return readInput === 0 ? null : counts[1] / readInput;
}

function dailyValue(cost, window) {
  const duration = window ? (window.end - window.start) / 86_400_000 : 0;
  return cost === null || !(duration > 0) ? null : cost / duration;
}

function windowsOverlap(first, second) {
  return Boolean(first && second && first.start < second.end && second.start < first.end);
}

function compareRuns(baseline, optimized, rates) {
  const baselineTokens = total(baseline);
  const optimizedTokens = total(optimized);
  const saved = baselineTokens - optimizedTokens;
  const percent = baselineTokens ? saved / baselineTokens : null;
  const baselineCategories = costComponents(baseline, rates);
  const optimizedCategories = costComponents(optimized, rates);
  return {
    baselineTokens, optimizedTokens, saved, percent,
    baselineCost: baselineCategories ? total(baselineCategories) : null,
    optimizedCost: optimizedCategories ? total(optimizedCategories) : null,
    baselineCategories, optimizedCategories,
  };
}

const form = document.querySelector("#calculator");
const runSettings = document.querySelector("#run-settings");
const forecastRuns = document.querySelector("#forecast-runs");
const forecastResult = document.querySelector("#run-forecast");
const forecastDays = document.querySelector("#tool-forecast-days");
const reportCards = document.querySelectorAll("[data-report]");
let recordedTools = null;
let lastComparison = null;
const loadedRuns = new Map();
const providersBySource = { Codex: "openai", "Claude Code": "claude", "Gemini on Vertex AI": "vertex" };
const results = document.querySelector("#results");
const estimateMode = document.querySelector("#estimate-mode");
const preInstallButton = document.querySelector("#show-pre-install");
const postInstallButton = document.querySelector("#show-post-install");
const reductionRate = document.querySelector("#reduction-rate");
const optimizedLegend = document.querySelector("#optimized-legend");
const optimizedHint = document.querySelector("#optimized-hint");
const emptyResults = results.innerHTML;
let savedOptimizedRun = null;
const categories = ["input", "cache", "output", "write"];
const number = new Intl.NumberFormat();
const percent = new Intl.NumberFormat(undefined, { style: "percent", maximumFractionDigits: 1 });
const dollars = new Intl.NumberFormat("en-US", { style: "currency", currency: "USD", maximumFractionDigits: 8 });
const pricingStatus = document.querySelector("#pricing-status");
const dataState = document.querySelector("#data-state");
const referencePricingButton = document.querySelector("#apply-reference-pricing");
const periodForecast = document.querySelector("#period-forecast");
const periodForecastContent = document.querySelector("#period-forecast-content");
let demoMode = false;
let manualPricing = false;
let pendingPricing = null;
let appliedPricingKey = null;

function updateDataState() {
  dataState.textContent = demoMode ? "Demo data · illustrative usage and rates"
    : estimateMode.checked ? "Estimated scenario · based on your baseline"
      : "Measured comparison · supplied usage, modeled cost";
}

function exitDemo(editedField) {
  if (!demoMode) return;
  demoMode = false;
  for (const run of ["baseline", "optimized", "rate"]) {
    for (const category of categories) {
      const field = form.elements.namedItem(run + "-" + category);
      if (field !== editedField) field.value = run !== "rate" && ["cache", "write"].includes(category) ? "0" : "";
    }
  }
  forecastRuns.value = "";
  manualPricing = false;
  pendingPricing = null;
  appliedPricingKey = null;
  referencePricingButton.hidden = true;
  if (!editedField || editedField.name.startsWith("baseline-")) setEstimateMode(true);
  savedOptimizedRun = null;
  clearComparison();
  updateDataState();
}

function renderPricingCatalog() {
  const table = document.querySelector("#pricing-rows");
  const reviewed = document.querySelector("#pricing-reviewed");
  const dateLabel = new Intl.DateTimeFormat("en", { dateStyle: "medium", timeZone: "UTC" })
    .format(new Date(pricingReviewedOn + "T00:00:00Z"));
  reviewed.append(" Catalog reviewed " + dateLabel + ".");
  for (const { label, url, models, conditions } of Object.values(modelPricing)) {
    for (const [model, rates] of Object.entries(models)) {
      const row = table.insertRow();
      const provider = document.createElement("a");
      provider.href = url;
      provider.textContent = label;
      row.insertCell().append(provider);
      row.insertCell().textContent = model;
      for (const rate of rates) row.insertCell().textContent = rate === null ? "—" : dollars.format(rate);
      row.insertCell().textContent = conditions[model];
    }
  }
}

function completeCaseStudy(study) {
  return Boolean(study && ["workload", "provider", "model", "validation", "methodology"].every(
    (field) => typeof study[field] === "string" && study[field].trim()
  ) && Array.isArray(study.tools) && study.tools.length > 0 &&
    study.tools.every((tool) => typeof tool === "string" && tool.trim()) &&
    [study.baselineTokens, study.optimizedTokens].every((count) => Number.isSafeInteger(count) && count >= 0) &&
    [study.baselineCost, study.optimizedCost].every((cost) => Number.isFinite(cost) && cost >= 0));
}

function renderCaseStudies(studies) {
  const results = document.querySelector("#case-study-results");
  const section = document.querySelector("#case-studies");
  for (const study of studies.filter(completeCaseStudy)) {
    const article = document.createElement("article");
    article.className = "case-result";
    const heading = document.createElement("h3");
    heading.textContent = study.workload;
    const fields = document.createElement("dl");
    const share = study.baselineTokens ? (study.baselineTokens - study.optimizedTokens) / study.baselineTokens : null;
    const entries = [
      ["Provider and model", study.provider + " · " + study.model],
      ["Tools", study.tools.join(", ")],
      ["Baseline usage", number.format(study.baselineTokens) + " tokens"],
      ["Optimized usage", number.format(study.optimizedTokens) + " tokens"],
      ["Measured token reduction", formatRatio(share)],
      ["Estimated API-equivalent cost reduction", dollars.format(study.baselineCost - study.optimizedCost)],
      ["Task completion and output quality", study.validation],
      ["Measurement methodology", study.methodology],
    ];
    for (const [label, value] of entries) {
      const term = document.createElement("dt");
      const description = document.createElement("dd");
      term.textContent = label;
      description.textContent = value;
      fields.append(term, description);
    }
    article.append(heading, fields);
    results.append(article);
    section.hidden = false;
  }
}

let hasModelRates = false;

function lookupPricing(provider, model) {
  const providerPricing = modelPricing[provider];
  const exact = model?.trim().toLowerCase();
  const name = providerPricing?.aliases?.[exact] ?? exact;
  const rates = providerPricing?.models[name];
  return Array.isArray(rates) ? { ...providerPricing, rates, condition: providerPricing.conditions[name] } : null;
}

function applyModelRates(provider, model) {
  const pricing = lookupPricing(provider, model);
  const key = pricing ? provider + ":" + model : null;
  pendingPricing = pricing;
  if (pendingPricing) pendingPricing.key = key;
  referencePricingButton.hidden = !pricing;
  if (!manualPricing && key && key === appliedPricingKey) return;
  appliedPricingKey = null;
  if (!manualPricing && (model || hasModelRates)) fillCounts("rate", categories.map(() => ""));
  hasModelRates = Boolean(model);
  if (manualPricing) {
    pricingStatus.textContent = "Custom rates retained. Confirm they apply to both runs and the selected model.";
    return;
  }
  if (!pricing) {
    pricingStatus.textContent = model
      ? "Automatic rates are unavailable for " + model + ". Enter your rates to estimate cost."
      : "No model name was included. Enter your rates to estimate cost.";
    return;
  }
  const link = document.createElement("a");
  link.href = pricing.url;
  link.textContent = "Provider pricing";
  pricingStatus.replaceChildren("Confirm the reference tier for " + model + ". " + pricing.condition + " ", link);
  document.querySelector("#cost-settings").open = true;
}

function parseUsageCsv(csv) {
  const lines = csv.trim().split(/\r?\n/).filter((line) => line.trim());
  const columns = lines.shift()?.split(",").map((value) => value.trim().replace(/^"([^"]*)"$/, "$1"));
  const expected = ["run", "uncached_input", "cached_input", "output"];
  if (columns?.length !== expected.length || expected.some((column, index) => columns[index] !== column)) {
    throw new Error("Use the column headings from the CSV template.");
  }
  const runs = new Map();
  for (const line of lines) {
    const [run, ...counts] = line.split(",").map((value) => value.trim().replace(/^"([^"]*)"$/, "$1"));
    if (!["baseline", "optimized"].includes(run) || runs.has(run)) {
      throw new Error("Include exactly one baseline row and one optimized row.");
    }
    if (counts.length !== 3 || counts.some((value) => !/^\d+$/.test(value) || Number(value) > 1e12)) {
      throw new Error("Enter three whole token counts per run, using 0 for any unused category.");
    }
    runs.set(run, counts.map(Number));
  }
  if (runs.size !== 2) throw new Error("Include both baseline and optimized rows to estimate savings.");
  return runs;
}

function readTokenCount(count) {
  if (!Number.isSafeInteger(count) || count < 0 || count > 1e12) {
    throw new Error("The JSON contains a missing or invalid token count.");
  }
  return count;
}

function providerUsage(record, provider) {
  if (!record || typeof record !== "object" || Array.isArray(record)) {
    throw new Error("Each JSON entry must be a usage object or completed API response.");
  }
  if (provider === "vertex") {
    const usage = record.usageMetadata ?? record;
    const input = readTokenCount(usage.promptTokenCount);
    const cached = readTokenCount(usage.cachedContentTokenCount ?? 0);
    const toolInput = readTokenCount(usage.toolUsePromptTokenCount ?? 0);
    const output = readTokenCount(usage.candidatesTokenCount ?? 0) +
      readTokenCount(usage.thoughtsTokenCount ?? 0);
    const uncached = readTokenCount(input - cached);
    return [readTokenCount(uncached + toolInput), cached, output, 0];
  }

  const usage = record.usage ?? record;
  if (provider === "claude") {
    if ("input_tokens_details" in usage) {
      throw new Error("These counts use OpenAI's format. Select OpenAI as the provider.");
    }
    return [
      readTokenCount(usage.input_tokens),
      readTokenCount(usage.cache_read_input_tokens ?? 0),
      readTokenCount(usage.output_tokens),
      readTokenCount(usage.cache_creation_input_tokens ?? 0),
    ];
  }

  if ("cache_read_input_tokens" in usage || "cache_creation_input_tokens" in usage) {
    throw new Error("These counts use Claude's format. Select Claude as the provider.");
  }
  const input = readTokenCount(usage.input_tokens ?? usage.prompt_tokens);
  const details = usage.input_tokens_details ?? usage.prompt_tokens_details;
  const cached = readTokenCount(details?.cached_tokens ?? 0);
  const written = readTokenCount(details?.cache_write_tokens ?? 0);
  return [
    readTokenCount(input - cached - written),
    cached,
    readTokenCount(usage.output_tokens ?? usage.completion_tokens),
    written,
  ];
}

function parseProviderFile(json, provider) {
  if (!Object.hasOwn(modelPricing, provider)) throw new Error("Choose a supported usage provider.");
  const parsed = JSON.parse(json);
  const responses = Array.isArray(parsed) ? parsed : [parsed];
  if (responses.length === 0) throw new Error("The usage file is empty.");
  const totals = categories.map(() => 0);
  const models = new Set();
  for (const response of responses) {
    const counts = providerUsage(response, provider);
    const model = provider === "vertex" ? response.modelVersion : response.model;
    if (typeof model === "string" && model.trim()) models.add(model.trim());
    counts.forEach((count, index) => { totals[index] = readTokenCount(totals[index] + count); });
  }
  if (models.size > 1) throw new Error("Use one model per comparison. This file contains several models.");
  return { totals, model: models.values().next().value };
}

function fillCounts(run, counts) {
  loadedRuns.delete(run);
  categories.forEach((category, index) => {
    form.elements.namedItem(run + "-" + category).value = counts[index] ?? 0;
  });
  if (run === "baseline" || run === "rate") updateToolEstimates();
  if (run === "rate") updateMeasuredSavings();
}

function values(prefix) {
  return categories.map((category) => {
    const value = form.elements.namedItem(prefix + "-" + category).valueAsNumber;
    return Number.isNaN(value) ? null : value;
  });
}

function estimateRun(baseline, reduction) {
  const [uncached, ...otherCounts] = baseline;
  return [uncached - Math.round(uncached * reduction / 100), ...otherCounts];
}

function refreshEstimate() {
  if (!estimateMode.checked) return;
  const baseline = values("baseline");
  const validBaseline = categories.every((category) =>
    form.elements.namedItem("baseline-" + category).validity.valid
  );
  if (!validBaseline || !reductionRate.validity.valid) {
    for (const category of categories) form.elements.namedItem("optimized-" + category).value = "";
    clearComparison();
    return;
  }
  fillCounts("optimized", estimateRun(baseline, reductionRate.valueAsNumber));
  if (form.checkValidity()) calculate();
}

function setEstimateMode(enabled) {
  if (enabled && preInstallButton.getAttribute("aria-pressed") === "false") {
    savedOptimizedRun = {
      counts: values("optimized"),
      source: loadedRuns.get("optimized"),
      baseline: values("baseline"),
    };
  }
  estimateMode.checked = enabled;
  preInstallButton.setAttribute("aria-pressed", String(enabled));
  postInstallButton.setAttribute("aria-pressed", String(!enabled));
  updateDataState();
  reductionRate.disabled = !enabled;
  for (const category of categories) form.elements.namedItem("optimized-" + category).readOnly = enabled;
  optimizedLegend.textContent = enabled ? "Optimized run (estimate)" : "Optimized run";
  optimizedHint.textContent = enabled
    ? "Calculated from your baseline and the percentage above."
    : "Enter counts from your second run.";
}

function calculate() {
  const baseline = values("baseline");
  const optimized = values("optimized");
  const result = compareRuns(baseline, optimized, values("rate"));
  lastComparison = result;
  const { baselineTokens, optimizedTokens, saved, baselineCost, optimizedCost } = result;
  const direction = saved < 0 ? "more tokens" : "tokens saved";
  const estimateLabel = estimateMode.checked ? "Estimated " : "";
  const relative = result.percent === null ? "" : ` (${percent.format(Math.abs(result.percent))})`;
  const scale = Math.max(baselineTokens, optimizedTokens, 1);
  const costDifference = baselineCost - optimizedCost;
  const cost = baselineCost === null || optimizedCost === null ? "" : dollars.format(Math.abs(costDifference));
  const costPercent = cost && baselineCost > 0 ? percent.format(Math.abs(costDifference) / baselineCost) : "";
  const breakdown = tokenLabels.map((name, index) =>
    `<tr><th scope="row">${name}</th><td>${number.format(baseline[index])}</td><td>${number.format(optimized[index])}</td></tr>`
  ).join("");
  results.innerHTML = `
    <div class="result-stats">
      <div><p class="metric">${formatCost(baselineCost)}</p><p>Baseline cost</p></div>
      <div><p class="metric">${formatCost(optimizedCost)}</p><p>${estimateLabel}optimized cost</p></div>
      <div>
        <p class="metric">${number.format(Math.abs(saved))}</p>
        <p>${demoMode || estimateMode.checked ? direction : saved < 0 ? "Measured token increase" : "Measured token reduction"}${relative}</p>
      </div>
      <div>
        <p class="metric">${cost || "—"}</p>
        <p>${cost ? (costDifference < 0 ? "API-equivalent estimated cost increase" : "API-equivalent estimated savings") + (costPercent ? " (" + costPercent + ")" : "") : "Add model rates to see cost"}</p>
      </div>
    </div>
    <p class="result-detail">Input cache-read ratio: baseline ${formatRatio(cacheReadRatio(baseline))} · optimized ${formatRatio(cacheReadRatio(optimized))}. Cache writes are excluded from this ratio and priced separately.</p>
    <p class="result-detail">${estimateMode.checked
      ? "Assumption: " + number.format(reductionRate.valueAsNumber) + "% less uncached input. Cache reads, cache writes, and output stay at baseline levels."
      : demoMode ? "Illustrative comparison using sample counts and rates."
        : "Observed totals do not establish optimization effectiveness when request volume, duration, or task complexity differ. Compare equivalent work."}</p>
    <div class="comparison">
      <label>Baseline · ${number.format(baselineTokens)} tokens
        <progress max="${scale}" value="${baselineTokens}" title="Baseline token total; the longer bar sets the chart scale."></progress>
      </label>
      <label>${estimateLabel}Optimized run · ${number.format(optimizedTokens)} tokens
        <progress max="${scale}" value="${optimizedTokens}" title="Optimized token total on the same scale as the baseline."></progress>
      </label>
    </div>
    <details class="token-breakdown">
      <summary>Token breakdown</summary>
      <p>Token classes use different prices. The bars above compare total token volume.</p>
      <table><thead><tr><th scope="col">Token class</th><th scope="col">Baseline</th><th scope="col">Optimized</th></tr></thead>
      <tbody>${breakdown}</tbody></table>
    </details>
    ${renderCostMix(result)}
    ${renderInsights(baseline, result.baselineCategories)}`;
  updateRunForecast();
  updatePeriodForecast();
}

const formatCost = (value) => value === null ? "—" : dollars.format(value);
const formatRatio = (value) => value === null ? "—" : percent.format(value);

function renderCostMix(result) {
  if (!result.baselineCategories && !result.optimizedCategories) return "";
  function contribution(amounts, totalCost, index) {
    if (!amounts) return "<td>—</td>";
    const share = totalCost > 0 ? amounts[index] / totalCost : 0;
    return `<td>${dollars.format(amounts[index])} · ${percent.format(share)}
      <progress aria-hidden="true" max="1" value="${share}"></progress></td>`;
  }
  return `<details class="token-breakdown" open>
    <summary>Cost contribution</summary>
    <table><thead><tr><th scope="col">Token class</th><th scope="col">Baseline</th><th scope="col">Optimized</th></tr></thead>
    <tbody>${tokenLabels.map((label, index) => `<tr><th scope="row">${label}</th>
      ${contribution(result.baselineCategories, result.baselineCost, index)}
      ${contribution(result.optimizedCategories, result.optimizedCost, index)}</tr>`).join("")}</tbody></table>
    </details>`;
}

function optimizationInsights(baseline, amounts) {
  const insights = [];
  const ratio = cacheReadRatio(baseline);
  if (ratio !== null && ratio >= 0.6) {
    insights.push(["Most input reads hit the cache (" + percent.format(ratio) + ").",
      "Estimate uncached-input reductions separately. A cache-heavy workload may have less room for that change."]);
  }
  const spend = amounts ? total(amounts) : 0;
  if (spend <= 0) return insights;
  const recommendations = [
    "Try context compression, terminal filtering, or semantic code retrieval on a comparable workload.",
    "Review repeated context and unnecessary requests while preserving useful cache hits.",
    "Review response verbosity and unnecessary agent iterations. Compare output quality before adopting changes.",
    "Review cache retention settings and whether later requests reuse the written context.",
  ];
  amounts.forEach((amount, index) => {
    if (amount / spend >= 0.25) {
      const label = tokenLabels[index];
      const verb = label.endsWith("s") ? "account for" : "accounts for";
      insights.push([label + " " + verb + " " + percent.format(amount / spend) + " of modeled baseline cost.",
        recommendations[index]]);
    }
  });
  return insights;
}

function renderInsights(baseline, amounts) {
  const insights = optimizationInsights(baseline, amounts);
  return `<details class="token-breakdown">
    <summary>Optimization insights</summary>
    <p>${demoMode ? "Illustrative observations from the demo." : "Observations from your baseline."} Suggestions are candidates to test.</p>
    ${insights.length ? "<ul>" + insights.map(([observation, suggestion]) =>
      `<li><strong>${observation}</strong> ${suggestion}</li>`).join("") + "</ul>"
      : "<p>No observation met the reporting thresholds. Complete model rates for cost-based insights.</p>"}
  </details>`;
}

function updatePeriodForecast() {
  const baselineWindow = loadedRuns.get("baseline");
  const optimizedWindow = estimateMode.checked ? baselineWindow : loadedRuns.get("optimized");
  periodForecast.hidden = dailyValue(0, baselineWindow) === null && dailyValue(0, optimizedWindow) === null;
  if (periodForecast.hidden) return;
  const daily = (run, window) => {
    const amounts = costComponents(values(run), values("rate"));
    return dailyValue(amounts ? total(amounts) : null, window);
  };
  const baseline = daily("baseline", baselineWindow);
  const optimized = daily("optimized", optimizedWindow);
  if (baseline === null && optimized === null) {
    periodForecastContent.textContent = "Complete the rates for the loaded usage to see a period-based cost forecast.";
    return;
  }
  const row = (title, days) => {
    const savings = baseline === null || optimized === null ? null : (baseline - optimized) * days;
    return `<tr><th scope="row">${title}</th>
      <td>${formatCost(baseline === null ? null : baseline * days)}</td>
      <td>${formatCost(optimized === null ? null : optimized * days)}</td>
      <td>${formatCost(savings)}</td></tr>`;
  };
  const durationLabel = (window) => dailyValue(0, window) === null ? "unavailable" :
    new Intl.NumberFormat(undefined, { maximumFractionDigits: 3 }).format((window.end - window.start) / 86_400_000) + " days";
  periodForecastContent.innerHTML = `<p>Each run is normalized by its actual selected duration. Baseline: ${durationLabel(baselineWindow)} · Optimized: ${durationLabel(optimizedWindow)}. Negative savings indicate a higher optimized cost.</p>
    <div class="forecast-table"><table><thead><tr><th scope="col">Period</th><th scope="col">Baseline</th><th scope="col">Optimized</th><th scope="col">Potential savings</th></tr></thead>
    <tbody>${row("Average day", 1)}${[30, 90, 365].map((days) => row(days + " days", days)).join("")}</tbody></table></div>`;
}

function clearComparison() {
  if (estimateMode.checked) {
    results.innerHTML = emptyResults;
  } else {
    results.innerHTML = '<div class="result-empty"><p><strong>Compare your usage after setup</strong></p>' +
      '<p>Load post-install usage and a comparable before-tools baseline to see measured token and cost savings.</p>' +
      '<a href="#inputs-title">Go to usage controls</a></div>';
  }
  lastComparison = null;
  updateRunForecast();
  updatePeriodForecast();
}

function updateRunForecast() {
  const runs = Number(forecastRuns.value);
  if (!lastComparison || !Number.isInteger(runs) || runs < 1 || runs > 1_000_000) {
    forecastResult.textContent = "Calculate a comparison and enter how often you run the task.";
    return;
  }
  const { saved, baselineCost, optimizedCost } = lastComparison;
  const monthly = saved * runs;
  const cost = (baselineCost - optimizedCost) * runs;
  const tokens = number.format(Math.abs(monthly)) + (monthly < 0 ? " more tokens" : " fewer tokens");
  const costText = baselineCost === null || optimizedCost === null ? "" :
    " · " + dollars.format(baselineCost * runs) + " baseline vs. " + dollars.format(optimizedCost * runs) +
    " optimized · " + dollars.format(Math.abs(cost)) + (cost < 0 ? " higher estimated cost" : " estimated cost saved");
  forecastResult.textContent = tokens + costText + " per month at " + number.format(runs) + " comparable runs.";
}

forecastRuns.addEventListener("input", updateRunForecast);
runSettings.addEventListener("invalid", () => { runSettings.open = true; }, true);
form.addEventListener("submit", (event) => {
  event.preventDefault();
  calculate();
  results.focus();
});

setEstimateMode(estimateMode.checked);
function chooseComparisonMode(enabled) {
  if (enabled === (preInstallButton.getAttribute("aria-pressed") === "true")) return;
  setEstimateMode(enabled);
  const runSelector = document.querySelector("#local-run");
  runSelector.value = enabled ? "baseline" : "optimized";
  runSelector.dispatchEvent(new Event("input"));
  if (enabled) {
    refreshEstimate();
  } else {
    if (!savedOptimizedRun?.baseline.every((value, index) => value === values("baseline")[index])) {
      savedOptimizedRun = null;
    }
    for (const [index, category] of categories.entries()) {
      form.elements.namedItem("optimized-" + category).value = savedOptimizedRun?.counts[index] ?? "";
    }
    if (savedOptimizedRun?.source) loadedRuns.set("optimized", savedOptimizedRun.source);
    else loadedRuns.delete("optimized");
    savedOptimizedRun = null;
    const valid = ["baseline", "optimized"].every((run) => categories.every(
      (category) => form.elements.namedItem(run + "-" + category).validity.valid
    ));
    if (valid) calculate();
    else clearComparison();
  }
}
estimateMode.addEventListener("change", () => chooseComparisonMode(estimateMode.checked));
preInstallButton.addEventListener("click", () => chooseComparisonMode(true));
postInstallButton.addEventListener("click", () => chooseComparisonMode(false));
form.addEventListener("input", (event) => {
  const run = event.target.name?.split("-")[0];
  if (run === "baseline" || run === "optimized") exitDemo(event.target);
  if (run === "baseline" || run === "optimized") loadedRuns.delete(run);
  const isRate = event.target.name?.startsWith("rate-");
  if (isRate) {
    manualPricing = true;
    appliedPricingKey = null;
    pricingStatus.textContent = "Using the rates entered below.";
    if (!estimateMode.checked && form.checkValidity()) calculate();
  }
  if (event.target === reductionRate || isRate || event.target.name?.startsWith("baseline-")) refreshEstimate();
  if (isRate || event.target.name === "baseline-input") updateToolEstimates();
  if (isRate) updateMeasuredSavings();
  if (isRate) updatePeriodForecast();
});

const fileInput = document.querySelector("#usage-file");
const uploadStatus = document.querySelector("#upload-status");
const costSettings = document.querySelector("#cost-settings");
costSettings.addEventListener("invalid", () => { costSettings.open = true; }, true);
referencePricingButton.addEventListener("click", () => {
  if (!pendingPricing) return;
  manualPricing = false;
  appliedPricingKey = pendingPricing.key;
  fillCounts("rate", [...pendingPricing.rates.slice(0, 3), ""]);
  pricingStatus.textContent = "Standard reference tier confirmed. Enter the cache-write rate if either run includes cache writes.";
  if (estimateMode.checked) refreshEstimate();
  else if (form.checkValidity()) calculate();
  updatePeriodForecast();
});
fileInput.addEventListener("change", async () => {
  const file = fileInput.files[0];
  if (!file) return;
  uploadStatus.textContent = "";
  try {
    if (file.size > 64 * 1024) throw new Error("Choose a CSV smaller than 64 KB.");
    const runs = parseUsageCsv(await file.text());
    if (fileInput.files[0] !== file) return;
    exitDemo();
    setEstimateMode(false);
    applyModelRates(null, null);
    for (const [run, counts] of runs) fillCounts(run, counts);
    uploadStatus.textContent = "Imported both runs. Model rates are optional.";
    form.requestSubmit();
  } catch (error) {
    if (fileInput.files[0] === file) uploadStatus.textContent = error.message;
  } finally {
    if (fileInput.files[0] === file) fileInput.value = "";
  }
});

const providerButton = document.querySelector("#import-provider");
const providerStatus = document.querySelector("#provider-status");
const providerSelect = document.querySelector("#usage-provider");
const baselineFile = document.querySelector("#baseline-provider-file");
const optimizedFile = document.querySelector("#optimized-provider-file");
providerButton.addEventListener("click", async () => {
  const files = [baselineFile.files[0], optimizedFile.files[0]];
  const provider = providerSelect.value;
  providerButton.disabled = true;
  providerStatus.textContent = "";
  try {
    if (!files[0]) throw new Error("Choose a baseline JSON file.");
    if (files.some((file) => file && file.size > 5 * 1024 * 1024)) {
      throw new Error("Choose JSON files of 5 MB or less.");
    }
    const [baseline, optimized] = await Promise.all(files.map(async (file) =>
      file ? parseProviderFile(await file.text(), provider) : null
    ));
    if (baselineFile.files[0] !== files[0] || optimizedFile.files[0] !== files[1] ||
        providerSelect.value !== provider) return;
    if (baseline.model && optimized?.model && baseline.model !== optimized.model) {
      throw new Error("These files report different models. Compare runs using the same model.");
    }
    exitDemo();
    fillCounts("baseline", baseline.totals);
    loadedRuns.set("baseline", { provider, model: baseline.model });
    applyModelRates(provider, baseline.model ?? optimized?.model);
    setEstimateMode(!optimized);
    if (optimized) {
      fillCounts("optimized", optimized.totals);
      loadedRuns.set("optimized", { provider, model: optimized.model });
    } else {
      refreshEstimate();
    }
    baselineFile.value = "";
    optimizedFile.value = "";
    providerStatus.textContent = optimized
      ? "Imported both usage files."
      : "Imported the baseline. The optimized values are an estimate.";
    form.requestSubmit();
  } catch (error) {
    providerStatus.textContent = error instanceof SyntaxError
      ? "The file is not valid JSON. Export the completed response or its usage object."
      : error.message;
  } finally {
    providerButton.disabled = false;
  }
});

function loadDemo(focus) {
  demoMode = true;
  setEstimateMode(false);
  fileInput.value = "";
  uploadStatus.textContent = "";
  baselineFile.value = "";
  optimizedFile.value = "";
  providerStatus.textContent = "";
  hasModelRates = false;
  manualPricing = false;
  pendingPricing = null;
  appliedPricingKey = null;
  referencePricingButton.hidden = true;
  pricingStatus.textContent = "Using example rates.";
  const sample = {
    baseline: [18_000, 6_000, 2_000],
    optimized: [9_000, 6_000, 1_800],
    rate: [2, 0.2, 8],
  };
  for (const [prefix, counts] of Object.entries(sample)) fillCounts(prefix, counts);
  forecastRuns.value = "1000";
  calculate();
  if (focus) results.focus();
}
document.querySelector("#example").addEventListener("click", () => loadDemo(true));
document.querySelector("#explore-demo").addEventListener("click", () => loadDemo(false));

function toolReduction(before, after, unit) {
  const difference = before - after;
  const share = before ? ` (${percent.format(Math.abs(difference) / before)})` : "";
  const direction = difference < 0 ? "increase" : "reduction";
  return `${number.format(Math.abs(difference))} ${unit} ${direction}${share}`;
}

function estimateToolSavings(baseline, share, reduction) {
  return Math.round(baseline * (share / 100) * (reduction / 100));
}

const toolEstimates = Array.from(document.querySelectorAll(".tool-estimate"), (section) => ({
  share: section.querySelector(".tool-share"),
  cut: section.querySelector(".tool-cut"),
  output: section.querySelector(".tool-projection"),
}));

function updateToolEstimates() {
  const input = form.elements.namedItem("baseline-input");
  const rate = form.elements.namedItem("rate-input");
  for (const { share, cut, output } of toolEstimates) {
    if (!input.validity.valid || !input.value) {
      output.textContent = "Load or enter a baseline to see this estimate.";
      continue;
    }
    if (!share.validity.valid || !cut.validity.valid) {
      output.textContent = "Enter percentages from 0 to 100.";
      continue;
    }
    const saved = estimateToolSavings(input.valueAsNumber, share.valueAsNumber, cut.valueAsNumber);
    const cost = rate.validity.valid && rate.value
      ? " · " + dollars.format(saved * rate.valueAsNumber / 1_000_000) + " estimated savings"
      : "";
    output.textContent = "About " + number.format(saved) + " fewer uncached tokens" + cost;
  }
}

for (const { share, cut } of toolEstimates) {
  share.addEventListener("input", updateToolEstimates);
  cut.addEventListener("input", updateToolEstimates);
}
updateToolEstimates();

const measuredInputs = Array.from(document.querySelectorAll(".tool-meter"), (meter) => {
  const [before, after] = meter.querySelectorAll("input");
  const output = meter.querySelector("output");
  return { meter, before, after, output };
});

function updateMeasuredSavings() {
  const rate = form.elements.namedItem("rate-input");
  const selectedRate = rate.validity.valid && rate.value ? rate.valueAsNumber : null;
  const days = Number(forecastDays.value);
  for (const card of reportCards) {
    if (!recordedTools) continue;
    const tool = card.dataset.report;
    const report = recordedTools[tool];
    const summary = card.querySelector(".report-summary");
    if (!report || !report.events) {
      summary.textContent = report ? "No savings events were recorded in the last 30 days."
        : "Could not read this tool’s report. Check that " + (tool === "rtk" ? "RTK" : "Headroom") +
          " is installed and run its savings command in the same terminal.";
      continue;
    }
    const cost = tool === "headroom" ? report.cost
      : selectedRate === null ? null : report.tokens * selectedRate / 1_000_000;
    const basis = tool === "headroom" ? "Headroom list-rate estimate" : "at your selected uncached-input rate";
    const costText = cost === null ? " · choose a model rate to estimate dollars"
      : " · " + dollars.format(cost) + " (" + basis + ")";
    const projection = "Next " + days + " days at the same pace: about " +
      number.format(Math.round(report.tokens * days / 30)) + " tokens" +
      (cost === null ? "" : " · " + dollars.format(cost * days / 30));
    summary.textContent = number.format(report.tokens) + " estimated tokens reduced in the last 30 days" +
      costText + ". " + projection + ".";
  }
  for (const { meter, before, after, output } of measuredInputs) {
    if (before.validity.badInput || after.validity.badInput ||
        !before.validity.valid || !after.validity.valid) {
      output.textContent = "Enter whole numbers from 0 to 1 trillion.";
      continue;
    }
    if (!before.value || !after.value) {
      output.textContent = "";
      continue;
    }
    const difference = before.valueAsNumber - after.valueAsNumber;
    const unit = meter.querySelector("select")?.value ?? meter.dataset.unit;
    const cost = unit === "estimated tokens" && selectedRate !== null
      ? " · " + dollars.format(Math.abs(difference) * selectedRate / 1_000_000) +
        (difference < 0 ? " estimated cost increase" : " estimated cost saved") : "";
    const uses = Number(meter.querySelector("#serena-monthly-uses")?.value);
    const hasForecast = Number.isInteger(uses) && uses > 0 && uses <= 1_000_000;
    const monthly = !hasForecast ? "" : ". Monthly forecast: " +
      toolReduction(before.valueAsNumber * uses, after.valueAsNumber * uses, unit) +
      (unit === "estimated tokens" && selectedRate !== null
        ? " · " + dollars.format(Math.abs(difference * uses) * selectedRate / 1_000_000) +
          (difference < 0 ? " estimated cost increase" : " estimated cost saved") : "");
    output.textContent = toolReduction(before.valueAsNumber, after.valueAsNumber, unit) + cost + monthly;
  }
}

for (const { meter } of measuredInputs) meter.addEventListener("input", updateMeasuredSavings);
forecastDays.addEventListener("change", updateMeasuredSavings);

const localUsage = document.querySelector("#local-usage");
const isLocalPage = localUsage.hasAttribute("data-local");
const connectorBase = isLocalPage ? "" : "http://127.0.0.1:8877";
function readFromConnector(path) {
  return fetch(connectorBase + path, {
    headers: { "X-Local-Calculator": "1" },
    cache: "no-store",
    credentials: "omit",
    redirect: "error",
    ...(isLocalPage ? {} : { targetAddressSpace: "loopback" }),
  });
}

const loadToolSavings = document.querySelector("#load-tool-savings");
const toolUsageStatus = document.querySelector("#tool-usage-status");
loadToolSavings.addEventListener("click", async () => {
  loadToolSavings.disabled = true;
  toolUsageStatus.textContent = "Reading local tool savings…";
  try {
    const response = await readFromConnector("/tool-savings");
    if (!response.ok) throw new Error("Local tool reports are unavailable.");
    recordedTools = await response.json();
    updateMeasuredSavings();
    for (const card of reportCards) card.open = true;
    toolUsageStatus.textContent = "Tool reports estimate reduced context. Use comparable provider runs to measure your combined savings.";
  } catch {
    toolUsageStatus.textContent = "Could not read tool reports. Start the latest local connector and allow this site to access it.";
  } finally {
    loadToolSavings.disabled = false;
  }
});

if (localUsage && !localUsage.hidden) {
  const target = document.querySelector("#local-run");
  const source = document.querySelector("#local-source");
  const hours = document.querySelector("#local-hours");
  const customPeriod = document.querySelector("#local-custom-period");
  const start = document.querySelector("#local-start");
  const end = document.querySelector("#local-end");
  const projectLabel = document.querySelector("#local-project-label");
  const project = document.querySelector("#local-project");
  const load = document.querySelector("#load-local-usage");
  const model = document.querySelector("#local-model");
  const status = document.querySelector("#local-usage-status");
  let models = [];
  let selectedWindow = null;
  let requestNumber = 0;
  if (!isLocalPage) load.textContent = "Connect and load usage";

  const now = new Date();
  for (const [field, date] of [[start, new Date(now.getTime() - 86400000)], [end, now]]) {
    field.value = new Date(date.getTime() - date.getTimezoneOffset() * 60000).toISOString().slice(0, 16);
  }
  document.querySelector("#local-timezone").textContent =
    "Times use your browser’s time zone (" + Intl.DateTimeFormat().resolvedOptions().timeZone + "). The end time is excluded.";

  function resetSource() {
    requestNumber += 1;
    projectLabel.hidden = source.value !== "Gemini on Vertex AI";
    customPeriod.hidden = hours.value !== "custom";
    model.replaceChildren(new Option("Load usage to see models", ""));
    model.disabled = true;
    status.textContent = "";
    load.disabled = false;
    models = [];
    selectedWindow = null;
  }

  function useModel(index) {
    const selection = models[index];
    if (!selection) return;
    const run = target.value;
    const provider = providersBySource[source.value];
    const context = { ...selectedWindow, provider, project: projectLabel.hidden ? "" : project.value.trim(), model: selection.model };
    const other = loadedRuns.get(run === "baseline" ? "optimized" : "baseline");
    if (other && (other.provider !== provider ||
        (other.project && context.project && other.project !== context.project) ||
        (other.model && other.model !== context.model))) {
      status.textContent = "Choose the same provider, project, and model for both runs.";
      return;
    }
    if (windowsOverlap(context, other)) {
      status.textContent = "Choose a date range that does not overlap the other run.";
      return;
    }
    const counts = selection.counts.map(readTokenCount);
    exitDemo();
    fillCounts(run, counts);
    applyModelRates(provider, selection.model);
    if (run === "optimized") {
      setEstimateMode(false);
      if (!recordedTools && !loadToolSavings.disabled) loadToolSavings.click();
    }
    loadedRuns.set(run, context);
    const runName = run === "baseline" ? "baseline" : "post-install";
    status.textContent = "Loaded " + selection.model + " as " + runName + " usage.";
    if (estimateMode.checked) {
      refreshEstimate();
    } else if (form.checkValidity()) {
      calculate();
    } else {
      lastComparison = null;
      updateRunForecast();
      results.textContent = run === "optimized"
        ? "Post-install usage loaded: " + number.format(counts.reduce((sum, count) => sum + count, 0)) +
          " tokens. Load a comparable baseline to calculate measured savings."
        : "Baseline loaded. Load or enter optimized usage to calculate measured savings.";
      updatePeriodForecast();
    }
  }

  for (const field of [target, source, hours, project, start, end]) field.addEventListener("input", resetSource);
  model.addEventListener("change", () => useModel(model.value));
  load.addEventListener("click", async () => {
    resetSource();
    const currentRequest = requestNumber;
    const to = hours.value === "custom" ? new Date(end.value) : new Date();
    const from = hours.value === "custom" ? new Date(start.value) : new Date(to - Number(hours.value) * 3600000);
    if (!(from < to)) {
      status.textContent = "Enter a start date and time before the end.";
      return;
    }
    const query = new URLSearchParams({ source: source.value, hours: "custom", start: from.toISOString(), end: to.toISOString() });
    if (!projectLabel.hidden) query.set("project", project.value.trim());
    status.textContent = "Reading usage…";
    load.disabled = true;
    try {
      const response = await readFromConnector("/local-usage?" + query);
      const data = await response.json();
      if (currentRequest !== requestNumber) return;
      if (!response.ok) throw new Error(data.error ?? "Could not load local usage.");
      if (data.partial) throw new Error("Some session files could not be read. Check local log access.");
      selectedWindow = { start: from.getTime(), end: to.getTime() };
      models = data.models;
      if (!models.length) throw new Error(data.notice ?? "No usage found for this period. Try a longer period or check your logs.");
      model.replaceChildren(new Option("Choose a model", ""), ...models.map(
        (item, index) => new Option(item.model, String(index))
      ));
      model.disabled = false;
      if (models.length === 1) {
        model.value = "0";
        useModel(0);
      }
      else status.textContent = "Choose a model to fill the selected run.";
    } catch (error) {
      if (currentRequest === requestNumber) {
        status.textContent = !isLocalPage && error instanceof TypeError
          ? "Could not connect. Start the local connector for this website address and allow local network access if your browser asks."
          : error.message;
      }
    } finally {
      if (currentRequest === requestNumber) load.disabled = false;
    }
  });
}

const themeToggle = document.querySelector("#theme-toggle");
function updateTheme(dark) {
  document.documentElement.dataset.theme = dark ? "dark" : "light";
  themeToggle.setAttribute("aria-pressed", String(dark));
}
updateTheme(window.matchMedia("(prefers-color-scheme: dark)").matches);
themeToggle.hidden = false;
themeToggle.addEventListener("click", () => updateTheme(themeToggle.getAttribute("aria-pressed") !== "true"));
renderPricingCatalog();
renderCaseStudies(verifiedCaseStudies);
loadDemo(false);
