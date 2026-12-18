const test = require("node:test");
const assert = require("node:assert/strict");
const { EventEmitter } = require("node:events");
const {
  StartApps,
  parseStartApps,
  readStartApps,
} = require("../app/start-apps");

const listed = [
  { Name: "PowerPoint", AppID: "Microsoft.Office.POWERPNT.EXE.15" },
  { Name: "Excel", AppID: "Microsoft.Office.EXCEL.EXE.15" },
  { Name: "Word", AppID: "Microsoft.Office.WINWORD.EXE.15" },
  { Name: "Microsoft Edge", AppID: "MSEdge" },
  { Name: "Outlook", AppID: "Microsoft.OutlookForWindows_8wekyb3d8bbwe!App" },
  { Name: "Outlook (classic)", AppID: "Microsoft.Office.OUTLOOK.EXE.15" },
  { Name: "WeChat", AppID: "{6D809377}\\Tencent\\Weixin\\Weixin.exe" },
  { Name: "PowerShell", AppID: "Microsoft.PowerShell_8wekyb3d8bbwe!App" },
  { Name: "Windows PowerShell", AppID: "{1AC1}\\powershell.exe" },
  { Name: "Terminal", AppID: "Microsoft.WindowsTerminal_8wekyb3d8bbwe!App" },
  { Name: "Developer Command Prompt for VS 2019", AppID: "Auto.{DC57}" },
  { Name: "Registry Editor", AppID: "{F38B}\\regedit.exe" },
  { Name: "Python 3.12 (64-bit)", AppID: "{6D80}\\Python312\\python.exe" },
];

test("any app in the Start menu is found by its shown name", () => {
  const apps = new StartApps(parseStartApps(JSON.stringify(listed)));
  for (const [text, name] of [
    ["PowerPoint", "PowerPoint"],
    ["powerpoint", "PowerPoint"],
    ["  Excel ", "Excel"],
    ["wechat", "WeChat"],
    ["edge", "Microsoft Edge"],
    ["Microsoft Edge", "Microsoft Edge"],
    ["outlook", "Outlook"],
    ["Microsoft PowerPoint", "PowerPoint"],
  ])
    assert.equal(apps.find(text).app?.name, name, text);
});

test("unknown names fail with close matches instead of guessing", () => {
  const apps = new StartApps(parseStartApps(JSON.stringify(listed)));
  const miss = apps.find("power point app");
  assert.equal(miss.app, undefined);
  assert.match(miss.reason, /not in the Start menu/);
  assert.match(miss.reason, /PowerPoint/);
  // Text that is not a name never reaches the list.
  for (const text of [
    "word /m",
    "word and type hello",
    "C:\\Apps\\Code.exe",
    "excel.exe",
    "shell:AppsFolder\\x!App",
    "https://example.org",
    "__proto__",
    "",
  ])
    assert.equal(apps.find(text).app, undefined, text);
});

test("command shells and system tools are refused even when installed", () => {
  const apps = new StartApps(parseStartApps(JSON.stringify(listed)));
  for (const text of [
    "PowerShell",
    "Windows PowerShell",
    "terminal",
    "Developer Command Prompt for VS 2019",
    "Registry Editor",
    "Python 3.12 (64-bit)",
  ]) {
    const found = apps.find(text);
    assert.equal(found.app, undefined, text);
    assert.match(found.reason, /won't open/, text);
  }
});

test("the list is read with a fixed command and no model text", async () => {
  let seen;
  const run = (file, args, options) => {
    seen = { file, args, options };
    const child = new EventEmitter();
    child.stdout = new EventEmitter();
    child.stderr = new EventEmitter();
    queueMicrotask(() => {
      child.stdout.emit("data", Buffer.from(JSON.stringify(listed)));
      child.emit("close", 0);
    });
    return child;
  };
  const apps = await readStartApps({ run, systemRoot: "C:\\Windows" });
  assert.equal(
    seen.file,
    "C:\\Windows\\System32\\WindowsPowerShell\\v1.0\\powershell.exe",
  );
  assert.equal(seen.options.shell, false);
  assert.ok(seen.args.includes("-NoProfile"));
  assert.equal(apps.length, listed.length);
  assert.deepEqual(apps[0], {
    name: "PowerPoint",
    id: "Microsoft.Office.POWERPNT.EXE.15",
  });
});

test("a single listed app parses, and bad output gives an empty list", () => {
  assert.deepEqual(parseStartApps(JSON.stringify(listed[0])), [
    { name: "PowerPoint", id: "Microsoft.Office.POWERPNT.EXE.15" },
  ]);
  assert.deepEqual(parseStartApps("not json"), []);
  assert.deepEqual(parseStartApps(JSON.stringify([{ Name: 1 }, null])), []);
});

test("launching uses explorer with the listed ID and no shell", async () => {
  const apps = new StartApps(parseStartApps(JSON.stringify(listed)));
  let seen;
  const run = (file, args, options) => {
    seen = { file, args, options };
    const child = new EventEmitter();
    child.unref = () => {};
    queueMicrotask(() => child.emit("spawn"));
    return child;
  };
  await apps.launch("powerpoint", { run, systemRoot: "C:\\Windows" });
  assert.equal(seen.file, "C:\\Windows\\explorer.exe");
  assert.deepEqual(seen.args, [
    "shell:AppsFolder\\Microsoft.Office.POWERPNT.EXE.15",
  ]);
  assert.equal(seen.options.shell, false);
  await assert.rejects(apps.launch("powershell", { run }), /won't open/);
});

test(
  "the open step accepts Start menu names on Windows only",
  { skip: process.platform !== "win32" && "Windows only" },
  (t) => {
    const { validate, useStartApps } = require("../app/commands");
    useStartApps(new StartApps(parseStartApps(JSON.stringify(listed))));
    t.after(() => useStartApps(new StartApps()));
    assert.deepEqual(validate([{ action: "open", text: "powerpoint" }]), [
      { action: "open", text: "PowerPoint" },
    ]);
    // Built-in names keep their own launcher.
    assert.deepEqual(validate([{ action: "open", text: "notepad" }]), [
      { action: "open", text: "notepad" },
    ]);
    assert.throws(
      () => validate([{ action: "open", text: "PowerShell" }]),
      /Unsupported app. Opensky won't open PowerShell/,
    );
    assert.throws(
      () => validate([{ action: "open", text: "C:\\x\\PowerPoint.exe" }]),
      /Unsupported app/,
    );
  },
);
