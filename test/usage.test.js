const test = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const os = require("node:os");
const path = require("node:path");
const {
  readUsage,
  estimateCost,
  UsageMeter,
  loadRates,
} = require("../app/usage");

const rates = {
  "gemini-4-live": {
    input: { TEXT: 0.75, IMAGE: 1, VIDEO: 1, AUDIO: 3 },
    output: { TEXT: 4.5, AUDIO: 12 },
  },
};
const raw = {
  promptTokenCount: 1300,
  responseTokenCount: 60,
  thoughtsTokenCount: 40,
  totalTokenCount: 1400,
  promptTokensDetails: [
    { modality: "TEXT", tokenCount: 1000 },
    { modality: "IMAGE", tokenCount: 258 },
    { modality: "AUDIO", tokenCount: 42 },
  ],
  responseTokensDetails: [
    { modality: "TEXT", tokenCount: 10 },
    { modality: "AUDIO", tokenCount: 50 },
  ],
};

test("usage is split by direction and modality", () => {
  const u = readUsage(raw);
  assert.equal(u.prompt, 1300);
  assert.equal(u.response, 60);
  assert.equal(u.thoughts, 40);
  assert.deepEqual(u.input, { TEXT: 1000, IMAGE: 258, AUDIO: 42 });
  assert.deepEqual(u.output, { TEXT: 10, AUDIO: 50 });
});

test("Vertex-style candidate fields are read too", () => {
  const u = readUsage({
    promptTokenCount: 5,
    candidatesTokenCount: 7,
    candidatesTokensDetails: [{ modality: "AUDIO", tokenCount: 7 }],
  });
  assert.equal(u.response, 7);
  assert.deepEqual(u.output, { AUDIO: 7 });
});

test("cost uses per-modality rates; thoughts bill as text output", () => {
  const c = estimateCost(readUsage(raw), rates["gemini-4-live"]);
  const expected =
    (1000 * 0.75 + 258 * 1 + 42 * 3 + 10 * 4.5 + 50 * 12 + 40 * 4.5) / 1e6;
  assert.equal(c.usd.toFixed(9), expected.toFixed(9));
  assert.deepEqual(c.unpriced, []);
});

test("missing details fall back to totals; unknown modalities are flagged", () => {
  const c = estimateCost(
    readUsage({
      promptTokenCount: 100,
      responseTokenCount: 10,
      promptTokensDetails: [{ modality: "DOCUMENT", tokenCount: 100 }],
    }),
    rates["gemini-4-live"],
  );
  assert.deepEqual(c.unpriced, ["input:DOCUMENT"]);
  assert.equal(c.usd, (10 * 4.5) / 1e6);
});

test("no rates means no guessed price", () => {
  assert.equal(estimateCost(readUsage(raw), undefined), null);
});

test("the meter keeps running totals without changing earlier results", () => {
  const meter = new UsageMeter(rates["gemini-4-live"]);
  const first = meter.add(raw);
  const second = meter.add(raw);
  assert.equal(first.totals.messages, 1);
  assert.equal(second.totals.messages, 2);
  assert.equal(second.totals.input.TEXT, 2000);
  assert.equal(second.totals.usd.toFixed(9), (first.cost.usd * 2).toFixed(9));
  assert.equal(first.totals.input.TEXT, 1000);
});

test("a rates file overrides the shipped defaults", () => {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), "opensky-rates-"));
  const file = path.join(dir, "pricing.json");
  fs.writeFileSync(
    file,
    JSON.stringify({ models: { m: { input: { TEXT: 9 }, output: {} } } }),
  );
  assert.equal(
    loadRates([path.join(dir, "missing.json"), file]).m.input.TEXT,
    9,
  );
  assert(loadRates([path.join(dir, "missing.json")])["gemini-4-live"]);
});
