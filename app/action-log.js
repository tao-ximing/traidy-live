// Append-only action log. One JSON object per line. Each line carries the
// SHA-256 of the previous line, so an edited, reordered or deleted line is
// detectable with verifyLog (or `npm run log:verify`).
//
// The file is only ever opened with the "a" (append) flag. Nothing in Opensky
// rewrites, truncates or deletes it.
const nodeFs = require("node:fs");
const path = require("node:path");
const crypto = require("node:crypto");

const FILE = "actions.jsonl";
const GENESIS = "genesis";
const MAX_TEXT = 2000;
const MAX_DEPTH = 8;
const TAIL_BYTES = 64 * 1024;
// Exact field names. Usage fields such as "tokenCount" must survive.
const SECRET_FIELD =
  /^(api[-_]?key|key|secret|password|passphrase|authorization|cookie|bearer|access[-_]?token|refresh[-_]?token|id[-_]?token)$/i;
const KEY_IN_URL = /([?&](?:key|access_token|token)=)[^&\s"]+/gi;
const BEARER = /\bBearer\s+[A-Za-z0-9._~+/=-]+/g;

const sha256 = (text) => crypto.createHash("sha256").update(text).digest("hex");

function cleanString(value) {
  if (value.startsWith("data:"))
    return "[image " + Math.round((value.length * 3) / 4) + " bytes]";
  const text = value
    .replace(KEY_IN_URL, "$1[redacted]")
    .replace(BEARER, "Bearer [redacted]");
  return text.length > MAX_TEXT
    ? text.slice(0, MAX_TEXT) + "…[" + text.length + " chars]"
    : text;
}

// Returns a new value. Never mutates the input.
function sanitize(value, depth = 0) {
  if (typeof value === "string") return cleanString(value);
  if (value == null || typeof value !== "object") {
    return typeof value === "function" || typeof value === "symbol"
      ? undefined
      : value;
  }
  if (depth >= MAX_DEPTH) return "[nested]";
  if (value instanceof Error) return { error: cleanString(value.message) };
  if (Buffer.isBuffer(value) || ArrayBuffer.isView(value))
    return "[binary " + value.byteLength + " bytes]";
  if (Array.isArray(value)) return value.map((v) => sanitize(v, depth + 1));
  return Object.fromEntries(
    Object.entries(value)
      .filter(([k]) => !SECRET_FIELD.test(k))
      .map(([k, v]) => [k, sanitize(v, depth + 1)])
      .filter(([, v]) => v !== undefined),
  );
}

// Reads only the end of the file to continue the sequence and the chain.
function lastLine(fs, file) {
  let fd;
  try {
    fd = fs.openSync(file, "r");
  } catch (e) {
    if (e.code === "ENOENT") return null;
    throw e;
  }
  try {
    const size = fs.fstatSync(fd).size;
    const length = Math.min(size, TAIL_BYTES);
    const buffer = Buffer.alloc(length);
    fs.readSync(fd, buffer, 0, length, size - length);
    const rows = buffer.toString("utf8").split("\n").filter(Boolean);
    return rows.at(-1) ?? null;
  } finally {
    fs.closeSync(fd);
  }
}

function seqOf(line) {
  try {
    return Number(JSON.parse(line).seq) || 0;
  } catch {
    return 0;
  }
}

function openActionLog({
  dir,
  session = crypto.randomUUID(),
  fs = nodeFs,
  clock = Date.now,
  mono = () => performance.now(),
  onError = (e) => console.error("Action log write failed:", e.message),
} = {}) {
  if (!dir) throw Error("openActionLog needs a directory.");
  fs.mkdirSync(dir, { recursive: true });
  const file = path.join(dir, FILE);
  const tail = lastLine(fs, file);
  let prev = tail ? sha256(tail) : GENESIS;
  let seq = tail ? seqOf(tail) : 0;
  let fd = fs.openSync(file, "a");
  const log = {
    file,
    session,
    healthy: true,
    write(type, data = {}) {
      if (fd == null) return null;
      const record = {
        seq: seq + 1,
        ts: new Date(clock()).toISOString(),
        t: Math.round(mono() * 10) / 10,
        session,
        type,
        ...sanitize(data),
        prev,
      };
      const line = JSON.stringify(record);
      try {
        fs.writeSync(fd, line + "\n");
      } catch (e) {
        log.healthy = false;
        onError(e);
        return null;
      }
      seq = record.seq;
      prev = sha256(line);
      return record;
    },
    close() {
      if (fd == null) return;
      try {
        fs.closeSync(fd);
      } finally {
        fd = null;
      }
    },
  };
  return log;
}

function verifyLog(text) {
  const rows = text.split("\n").filter(Boolean);
  let prev = GENESIS;
  let seq = 0;
  for (const [i, row] of rows.entries()) {
    let record;
    try {
      record = JSON.parse(row);
    } catch {
      return { ok: false, count: rows.length, line: i + 1, reason: "not JSON" };
    }
    if (record.prev !== prev)
      return {
        ok: false,
        count: rows.length,
        line: i + 1,
        reason: "hash chain broken",
      };
    if (record.seq !== seq + 1)
      return {
        ok: false,
        count: rows.length,
        line: i + 1,
        reason: "sequence gap",
      };
    prev = sha256(row);
    seq = record.seq;
  }
  return { ok: true, count: rows.length };
}

module.exports = { openActionLog, verifyLog, sanitize, FILE };
