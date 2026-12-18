const test = require("node:test");
const assert = require("node:assert/strict");
const { keepOnTop } = require("../app/controls/review");

function fakePanel() {
  const calls = [];
  return {
    calls,
    destroyed: false,
    isDestroyed() {
      return this.destroyed;
    },
    setAlwaysOnTop: (on, level) => calls.push(["level", on, level]),
    moveTop: () => calls.push(["top"]),
  };
}
function fakeTimers() {
  let tick;
  return {
    setInterval: (fn) => ((tick = fn), 1),
    clearInterval: () => (tick = null),
    fire: () => tick?.(),
  };
}

test("the question rises above a window another app opens over it", () => {
  const panel = fakePanel(),
    timers = fakeTimers();
  keepOnTop(panel, () => true, 400, timers);
  assert.deepEqual(panel.calls.at(-1), ["top"]);
  panel.calls.length = 0;
  // Word opens its save dialog on top; the next tick raises the question again.
  timers.fire();
  assert.deepEqual(panel.calls, [["level", true, "screen-saver"], ["top"]]);
});

test("raising stops when the question is answered or closed, and never answers it", () => {
  const panel = fakePanel(),
    timers = fakeTimers();
  let waiting = true;
  const stop = keepOnTop(panel, () => waiting, 400, timers);
  waiting = false;
  panel.calls.length = 0;
  timers.fire();
  assert.deepEqual(panel.calls, []);
  stop();
  panel.destroyed = true;
  timers.fire();
  assert.deepEqual(panel.calls, []);
});
