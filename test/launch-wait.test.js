const test = require("node:test");
const assert = require("node:assert/strict");
const { waitForNewWindow } = require("../app/launch-wait");

function clock() {
  let t = 0;
  return {
    now: () => t,
    delay: async (ms) => {
      t += ms;
    },
  };
}

test("waits until a different window comes to the front", async () => {
  const { now, delay } = clock();
  const fronts = ["start", "start", "start", "word"];
  let checks = 0;
  const result = await waitForNewWindow({
    before: "start",
    active: () => fronts.shift() ?? "word",
    ours: () => false,
    check: async () => checks++,
    delay,
    now,
  });
  assert.equal(result, "opened");
  assert.ok(checks >= 4, "takeover is checked while waiting");
});

test("the bar coming to the front does not count as the app", async () => {
  const { now, delay } = clock();
  const fronts = ["bar", "bar", "word"];
  const result = await waitForNewWindow({
    before: "start",
    active: () => fronts.shift() ?? "word",
    ours: (w) => w === "bar",
    check: async () => {},
    delay,
    now,
  });
  assert.equal(result, "opened");
});

test("gives up after the timeout and says the app is still starting", async () => {
  const { now, delay } = clock();
  const result = await waitForNewWindow({
    before: "start",
    active: () => "start",
    ours: () => false,
    check: async () => {},
    delay,
    now,
    timeout: 1000,
  });
  assert.equal(result, "timeout");
  assert.ok(now() >= 1000 && now() < 1500);
});

test("a takeover or cancel while waiting stops the wait", async () => {
  const { now, delay } = clock();
  await assert.rejects(
    waitForNewWindow({
      before: "start",
      active: () => "start",
      ours: () => false,
      check: async () => {
        if (now() >= 300) throw Error("Paused · You took control");
      },
      delay,
      now,
    }),
    /You took control/,
  );
});

test("a splash screen replaced by the main window waits for the main window", async () => {
  const { now, delay } = clock();
  // Word shows a splash for 0.6 s, then its start window.
  const front = () => (now() < 600 ? "splash" : "word");
  const result = await waitForNewWindow({
    before: "desktop",
    active: front,
    ours: () => false,
    check: async () => {},
    delay,
    now,
  });
  assert.equal(result, "opened");
  assert.ok(now() >= 600 + 800, "waited for the main window to stay in front");
});
