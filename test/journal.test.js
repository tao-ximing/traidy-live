const test = require("node:test");
const assert = require("node:assert/strict");
const { Journal } = require("../app/journal");

const memoryLog = () => {
  const rows = [];
  return {
    rows,
    healthy: true,
    write: (type, data) => rows.push({ type, ...data }),
  };
};
const rates = {
  "gemini-4-live": { input: { TEXT: 1 }, output: { TEXT: 2 } },
};

test("usage is priced per live session and totals land in the session end", () => {
  const log = memoryLog();
  const journal = new Journal(log, rates);
  journal.startLive({ provider: "gemini", model: "gemini-4-live" });
  journal.event("model_usage", {
    raw: { promptTokenCount: 1000000, responseTokenCount: 0 },
  });
  journal.event("model_usage", {
    raw: { promptTokenCount: 0, responseTokenCount: 500000 },
  });
  journal.event("live_close", { framesSent: 3 });
  const usage = log.rows.filter((r) => r.type === "model_usage");
  assert.equal(usage[0].usd, 1);
  assert.equal(usage[1].sessionUsd, 2);
  const end = log.rows.find((r) => r.type === "live_session_end");
  assert.equal(end.reason, "closed");
  assert.equal(end.usage.usd, 2);
  assert(
    log.rows.every((r) => r.type === "live_session_start" || r.live === 1),
  );
  journal.write("after");
  assert.equal(log.rows.at(-1).live, undefined);
});

test("an unknown model is logged without a guessed price", () => {
  const log = memoryLog();
  const journal = new Journal(log, rates);
  journal.startLive({ provider: "gemini", model: "gemini-3.8-live" });
  journal.event("model_usage", { raw: { promptTokenCount: 10 } });
  assert.equal(log.rows[0].priced, false);
  assert.equal(log.rows[1].usd, null);
});

test("without a log every call is a no-op", () => {
  const journal = new Journal(null);
  assert.equal(journal.write("x"), undefined);
  assert.equal(journal.healthy, false);
});
