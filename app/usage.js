// Model usage and cost estimates from provider usage metadata.
//
// Gemini Live sends usageMetadata on server messages. Google's billing for
// Live re-processes session history per turn, and the console is the final
// authority. We log every raw usage message so totals can be recomputed if
// the accounting rules turn out different from this estimate.
const fs = require("node:fs");
const path = require("node:path");

const SHIPPED_RATES = path.join(__dirname, "pricing.json");

function byModality(list) {
  if (!Array.isArray(list)) return {};
  return Object.fromEntries(
    list
      .filter((d) => d && typeof d.modality === "string")
      .map((d) => [d.modality, Number(d.tokenCount) || 0]),
  );
}

const num = (v) => Number(v) || 0;

function readUsage(raw = {}) {
  return {
    prompt: num(raw.promptTokenCount),
    response: num(raw.responseTokenCount ?? raw.candidatesTokenCount),
    cached: num(raw.cachedContentTokenCount),
    toolPrompt: num(raw.toolUsePromptTokenCount),
    thoughts: num(raw.thoughtsTokenCount),
    total: num(raw.totalTokenCount),
    input: byModality(raw.promptTokensDetails),
    output: byModality(
      raw.responseTokensDetails ?? raw.candidatesTokensDetails,
    ),
    cache: byModality(raw.cacheTokensDetails),
    tool: byModality(raw.toolUsePromptTokensDetails),
  };
}

const sum = (counts) => Object.values(counts).reduce((a, b) => a + b, 0);

// Rates are USD per one million tokens, keyed by modality.
function priceSide(counts, total, table = {}, side, unpriced) {
  const detailed = Object.keys(counts).length > 0;
  const entries = detailed ? Object.entries(counts) : [["TEXT", total]];
  return entries.reduce((usd, [modality, tokens]) => {
    const rate = table[modality];
    if (rate == null) {
      if (tokens) unpriced.push(side + ":" + modality);
      return usd;
    }
    return usd + tokens * rate;
  }, 0);
}

function estimateCost(usage, rates) {
  if (!rates) return null;
  const unpriced = [];
  const input = priceSide(
    usage.input,
    usage.prompt,
    rates.input,
    "input",
    unpriced,
  );
  const output = priceSide(
    usage.output,
    usage.response,
    rates.output,
    "output",
    unpriced,
  );
  // Thinking tokens bill as output text.
  const thoughts = usage.thoughts * (rates.output?.TEXT ?? 0);
  return { usd: (input + output + thoughts) / 1e6, unpriced };
}

const addCounts = (a, b) =>
  Object.fromEntries(
    [...new Set([...Object.keys(a), ...Object.keys(b)])].map((k) => [
      k,
      (a[k] || 0) + (b[k] || 0),
    ]),
  );

const EMPTY_TOTALS = Object.freeze({
  messages: 0,
  prompt: 0,
  response: 0,
  thoughts: 0,
  cached: 0,
  input: {},
  output: {},
  usd: 0,
  priced: true,
});

class UsageMeter {
  constructor(rates) {
    this.rates = rates;
    this.totals = EMPTY_TOTALS;
  }
  add(raw) {
    const usage = readUsage(raw);
    const cost = estimateCost(usage, this.rates);
    const t = this.totals;
    this.totals = Object.freeze({
      messages: t.messages + 1,
      prompt: t.prompt + usage.prompt,
      response: t.response + usage.response,
      thoughts: t.thoughts + usage.thoughts,
      cached: t.cached + usage.cached,
      input: addCounts(t.input, usage.input),
      output: addCounts(t.output, usage.output),
      usd: t.usd + (cost?.usd ?? 0),
      priced: t.priced && !!cost && cost.unpriced.length === 0,
    });
    return { usage, cost, totals: this.totals };
  }
}

// First readable file wins. The shipped file is always the last fallback.
function loadRates(paths = []) {
  for (const file of [...paths, SHIPPED_RATES]) {
    if (!file) continue;
    let text;
    try {
      text = fs.readFileSync(file, "utf8");
    } catch (e) {
      if (e.code === "ENOENT") continue;
      throw e;
    }
    const parsed = JSON.parse(text);
    if (!parsed?.models || typeof parsed.models !== "object")
      throw Error("Pricing file has no models: " + file);
    return parsed.models;
  }
  return {};
}

module.exports = { readUsage, estimateCost, UsageMeter, loadRates, sum };
