const test = require("node:test");
const assert = require("node:assert/strict");
const { waitMs } = require("../app/commands");

test("a wait step lasts the seconds the model asked for, within limits", () => {
  assert.equal(waitMs({ action: "wait" }), 400);
  assert.equal(waitMs({ action: "wait", seconds: 2 }), 2000);
  assert.equal(waitMs({ action: "wait", seconds: 0.1 }), 400);
  assert.equal(waitMs({ action: "wait", seconds: 60 }), 5000);
  assert.equal(waitMs({ action: "wait", seconds: "3" }), 400);
  assert.equal(waitMs({ action: "wait", seconds: NaN }), 400);
});
