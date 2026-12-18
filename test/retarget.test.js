const test = require("node:test");
const assert = require("node:assert/strict");
const { typeWindowsText } = require("../app/input-guard");

function driver(fronts) {
  const typed = [];
  return {
    typed,
    active: () => (fronts.length ? fronts.shift() : "other"),
    type: async (c) => typed.push(c),
  };
}
const noDelay = async () => {};
const noCheck = async () => {};

test("a window change before the first character marks nothing typed", async () => {
  const d = driver(["other"]);
  const error = await typeWindowsText(
    "hi",
    d,
    noCheck,
    noDelay,
    "editor",
  ).catch((e) => e);
  assert.match(error.message, /target changed/);
  assert.equal(error.retarget, true);
  assert.equal(error.typed, 0);
  assert.deepEqual(d.typed, []);
});

test("a window change after typing started reports what was typed", async () => {
  const d = driver(["editor", "editor", "other"]);
  const error = await typeWindowsText(
    "hey",
    d,
    noCheck,
    noDelay,
    "editor",
  ).catch((e) => e);
  assert.match(error.message, /target changed/);
  assert.equal(error.retarget, true);
  assert.equal(error.typed, 2);
  assert.deepEqual(d.typed, ["h", "e"]);
});

test("no window at all is ambiguous and never goes back to the model", async () => {
  const d = driver(["editor", null]);
  const error = await typeWindowsText(
    "hey",
    d,
    noCheck,
    noDelay,
    "editor",
  ).catch((e) => e);
  assert.equal(error.retarget, false);
  assert.deepEqual(d.typed, ["h"]);
});
