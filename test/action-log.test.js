const test = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const os = require("node:os");
const path = require("node:path");
const { openActionLog, verifyLog, sanitize } = require("../app/action-log");

const tempDir = () => fs.mkdtempSync(path.join(os.tmpdir(), "opensky-log-"));
const lines = (file) =>
  fs.readFileSync(file, "utf8").trim().split("\n").map(JSON.parse);

test("each record is one JSON line with sequence, times and session", () => {
  const log = openActionLog({ dir: tempDir(), session: "s1" });
  log.write("session_start", { model: "gemini-4-live" });
  log.write("turn_start", { source: "text", text: "open notepad" });
  log.close();
  const [a, b] = lines(log.file);
  assert.equal(a.seq, 1);
  assert.equal(b.seq, 2);
  assert.equal(a.session, "s1");
  assert.equal(a.type, "session_start");
  assert.equal(a.model, "gemini-4-live");
  assert.match(a.ts, /^\d{4}-\d\d-\d\dT/);
  assert.equal(typeof a.t, "number");
  assert.equal(b.text, "open notepad");
});

test("a reopened log continues the sequence and the hash chain", () => {
  const dir = tempDir();
  const first = openActionLog({ dir, session: "a" });
  first.write("one");
  first.close();
  const second = openActionLog({ dir, session: "b" });
  second.write("two");
  second.close();
  const records = lines(second.file);
  assert.deepEqual(
    records.map((r) => r.seq),
    [1, 2],
  );
  assert.deepEqual(verifyLog(fs.readFileSync(second.file, "utf8")), {
    ok: true,
    count: 2,
  });
});

test("verification finds an edited or deleted line", () => {
  const log = openActionLog({ dir: tempDir(), session: "s" });
  for (const n of [1, 2, 3]) log.write("step", { n });
  log.close();
  const text = fs.readFileSync(log.file, "utf8");
  const edited = text.replace('"n":2', '"n":9');
  assert.deepEqual(verifyLog(edited), {
    ok: false,
    count: 3,
    line: 3,
    reason: "hash chain broken",
  });
  const rows = text.trim().split("\n");
  const deleted = [rows[0], rows[2]].join("\n") + "\n";
  assert.equal(verifyLog(deleted).ok, false);
  assert.equal(verifyLog(deleted).line, 2);
});

test("the file is only ever opened for appending", () => {
  const dir = tempDir();
  const flags = [];
  const spy = {
    ...fs,
    openSync: (file, flag, ...rest) => {
      flags.push(flag);
      return fs.openSync(file, flag, ...rest);
    },
  };
  const log = openActionLog({ dir, session: "s", fs: spy });
  log.write("x");
  log.close();
  assert(flags.length > 0);
  assert(flags.every((f) => f === "a" || f === "r"));
});

test("secrets, images and huge strings never reach the log", () => {
  const clean = sanitize({
    apiKey: "AIza-secret",
    nested: { authorization: "Bearer x", password: "hunter2" },
    url: "wss://host/path?key=AIza-secret&alt=1",
    frame: "data:image/jpeg;base64,/9j/AAAA",
    long: "a".repeat(5000),
    usage: { promptTokensDetails: [{ modality: "TEXT", tokenCount: 5 }] },
  });
  const text = JSON.stringify(clean);
  assert(!text.includes("AIza-secret"));
  assert(!text.includes("hunter2"));
  assert(!text.includes("Bearer x"));
  assert(!text.includes("/9j/"));
  assert.equal(clean.url, "wss://host/path?key=[redacted]&alt=1");
  assert.match(clean.frame, /^\[image/);
  assert(clean.long.length < 2100);
  // Token counts are data, not credentials.
  assert.equal(clean.usage.promptTokensDetails[0].tokenCount, 5);
});

test("a failed write marks the log unhealthy instead of throwing", () => {
  const broken = {
    ...fs,
    writeSync: () => {
      throw Error("disk full");
    },
  };
  const errors = [];
  const log = openActionLog({
    dir: tempDir(),
    session: "s",
    fs: broken,
    onError: (e) => errors.push(e.message),
  });
  assert.equal(log.healthy, true);
  log.write("x");
  assert.equal(log.healthy, false);
  assert.deepEqual(errors, ["disk full"]);
  log.close();
});
