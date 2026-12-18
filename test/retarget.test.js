const test = require("node:test");
const assert = require("node:assert/strict");
const { typeWindowsText } = require("../app/input-guard");

function driver(fronts) {
  const typed = [];
  return {
    typed,
    active: () => fronts.shift() ?? "other",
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
  assert.deepEqual(d.typed, []);
});

test("a window change after typing started stays a hard stop", async () => {
  const d = driver(["editor", "other"]);
  const error = await typeWindowsText(
    "hi",
    d,
    noCheck,
    noDelay,
    "editor",
  ).catch((e) => e);
  assert.match(error.message, /target changed/);
  assert.equal(error.retarget, false);
  assert.deepEqual(d.typed, ["h"]);
});
