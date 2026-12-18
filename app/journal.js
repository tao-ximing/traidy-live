// Session-level view over the append-only action log. It numbers live
// sessions, prices model usage as it arrives and writes session totals.
const { UsageMeter } = require("./usage");

class Journal {
  constructor(log, rates = {}) {
    this.log = log;
    this.rates = rates;
    this.lives = 0;
    this.live = null;
  }
  get healthy() {
    return !!this.log?.healthy;
  }
  write(type, data = {}) {
    return this.log?.write(
      type,
      this.live ? { live: this.live.id, ...data } : data,
    );
  }
  // One live session = one model connection lifetime (one Client object).
  startLive({ provider, model }) {
    this.endLive("replaced");
    this.live = {
      id: ++this.lives,
      model,
      meter: new UsageMeter(this.rates[model]),
      startedAt: performance.now(),
    };
    this.write("live_session_start", {
      provider,
      model,
      priced: !!this.rates[model],
    });
    return this.live.id;
  }
  endLive(reason) {
    const live = this.live;
    if (!live) return;
    this.write("live_session_end", {
      reason,
      ms: Math.round(performance.now() - live.startedAt),
      usage: live.meter.totals,
    });
    this.live = null;
  }
  // Callback handed to model clients.
  event(type, data = {}) {
    if (type === "model_usage" && this.live) {
      const { usage, cost, totals } = this.live.meter.add(data.raw);
      return this.write(type, {
        ...data,
        usage,
        usd: cost?.usd ?? null,
        unpriced: cost?.unpriced,
        sessionUsd: totals.usd,
      });
    }
    const record = this.write(type, data);
    if (type === "live_close") this.endLive("closed");
    return record;
  }
}

module.exports = { Journal };
