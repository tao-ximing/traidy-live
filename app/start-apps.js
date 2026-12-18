// Open any app a person can start from the Windows Start menu, by the name
// the Start menu shows. Windows lists those apps with Get-StartApps (desktop
// shortcuts and Store apps alike) and starts each one through
// shell:AppsFolder\<AppID>.
//
// Safety:
// - The model only supplies a name. The launch target always comes from the
//   system's own list, never from model or screen text.
// - The list is read with one fixed PowerShell command. No model text is ever
//   passed to a shell, and launching runs explorer.exe with shell: false.
// - Command shells, script runtimes and system tools are refused even when
//   installed: opening one would let typed text run as a command.
const { spawn } = require("node:child_process");
const { win32: path } = require("node:path");

const LIST_COMMAND =
  "[Console]::OutputEncoding=[Text.Encoding]::UTF8;" +
  "Get-StartApps | Select-Object Name,AppID | ConvertTo-Json -Compress";
const READ_TIMEOUT_MS = 10000;
// A name as the Start menu shows it: letters, digits and a little punctuation.
// No paths, URLs, arguments, drive letters or file extensions.
const NAME = /^[\p{L}\p{N}][\p{L}\p{N} .()&+'’-]{0,79}$/u;
const REFUSED =
  /\b(power ?shell|command prompt|terminal|cmd|bash|wsl|ubuntu|debian|kali|registry editor|regedit|task scheduler|services|computer management|group policy|windows tools|control panel|system configuration|disk management|event viewer|python|node\.js|anaconda|console)\b/i;

const normal = (text) => text.trim().toLowerCase().replace(/\s+/g, " ");
const bare = (text) => text.replace(/^microsoft /, "");

function parseStartApps(json) {
  let data;
  try {
    data = JSON.parse(json);
  } catch {
    return [];
  }
  return (Array.isArray(data) ? data : [data])
    .filter(
      (a) =>
        a &&
        typeof a.Name === "string" &&
        a.Name.trim() &&
        typeof a.AppID === "string" &&
        a.AppID.trim(),
    )
    .map((a) => ({ name: a.Name.trim(), id: a.AppID.trim() }));
}

function readStartApps({
  run = spawn,
  systemRoot = process.env.SystemRoot || "C:\\Windows",
  timeout = READ_TIMEOUT_MS,
} = {}) {
  const file = path.join(
    systemRoot,
    "System32",
    "WindowsPowerShell",
    "v1.0",
    "powershell.exe",
  );
  return new Promise((resolve, reject) => {
    const child = run(
      file,
      ["-NoProfile", "-NonInteractive", "-Command", LIST_COMMAND],
      { shell: false, windowsHide: true },
    );
    const chunks = [];
    const timer = setTimeout(() => {
      child.kill?.();
      reject(Error("Reading the Start menu took too long."));
    }, timeout);
    child.stdout.on("data", (chunk) => chunks.push(chunk));
    child.once("error", (e) => {
      clearTimeout(timer);
      reject(e);
    });
    child.once("close", (code) => {
      clearTimeout(timer);
      if (code !== 0)
        return reject(Error("Could not read the Start menu (" + code + ")."));
      resolve(parseStartApps(Buffer.concat(chunks).toString("utf8")));
    });
  });
}

class StartApps {
  constructor(list = []) {
    this.list = list;
  }
  get size() {
    return this.list.length;
  }
  // Returns { app } or { reason } that can be shown to the model.
  find(text) {
    if (typeof text !== "string" || !NAME.test(text.trim()))
      return { reason: "Not an app name" };
    const want = normal(text);
    const app =
      this.list.find((a) => normal(a.name) === want) ??
      this.list.find((a) => bare(normal(a.name)) === bare(want));
    if (app && REFUSED.test(app.name))
      return {
        reason: `Opensky won't open ${app.name}: command shells and system tools are not allowed`,
      };
    if (app) return { app };
    const words = want.split(" ").filter((w) => w.length >= 3);
    const close = this.list
      .filter((a) => !REFUSED.test(a.name))
      .filter((a) => {
        const name = normal(a.name).replace(/\s+/g, "");
        return words.some((w) => name.includes(w)) || name.includes(want);
      })
      .slice(0, 5)
      .map((a) => a.name);
    return {
      reason:
        `"${text.trim()}" is not in the Start menu` +
        (close.length ? ". Close matches: " + close.join(", ") : ""),
    };
  }
  async launch(
    text,
    { run = spawn, systemRoot = process.env.SystemRoot } = {},
  ) {
    const { app, reason } = this.find(text);
    if (!app) throw Error(reason);
    const explorer = path.join(systemRoot || "C:\\Windows", "explorer.exe");
    await new Promise((resolve, reject) => {
      const child = run(explorer, ["shell:AppsFolder\\" + app.id], {
        shell: false,
        detached: true,
        stdio: "ignore",
      });
      child.once("error", reject);
      child.once("spawn", () => {
        child.unref();
        resolve();
      });
    });
    return app.name;
  }
}

module.exports = { StartApps, parseStartApps, readStartApps };
