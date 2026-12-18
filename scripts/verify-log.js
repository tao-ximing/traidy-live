// Checks the action log's hash chain: node scripts/verify-log.js [file]
// Default file: %APPDATA%/Opensky/logs/actions.jsonl (Windows).
const fs = require("node:fs");
const os = require("node:os");
const path = require("node:path");
const { verifyLog, FILE } = require("../app/action-log");

function defaultFile() {
  const base =
    process.platform === "win32"
      ? process.env.APPDATA
      : process.platform === "darwin"
        ? path.join(os.homedir(), "Library", "Application Support")
        : process.env.XDG_CONFIG_HOME || path.join(os.homedir(), ".config");
  return path.join(base, "Opensky", "logs", FILE);
}

const file = process.argv[2] || defaultFile();
const result = verifyLog(fs.readFileSync(file, "utf8"));
console.log(
  result.ok
    ? `OK: ${result.count} records, chain intact (${file})`
    : `BROKEN at line ${result.line} of ${result.count}: ${result.reason} (${file})`,
);
process.exitCode = result.ok ? 0 : 1;
