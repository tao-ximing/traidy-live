const test = require("node:test");
const assert = require("node:assert/strict");
const { readFileSync } = require("node:fs");
const { createRequire } = require("node:module");
const { compileFunction } = require("node:vm");
const { EventEmitter } = require("node:events");
const { linux } = require("../app/linux");

// Run the real batch dispatcher and Guard on a desktop with two windows.
// The screen image is identical when only the keyboard focus changes.
function desktop(platform, reviewMode = "all") {
  const state = {
    focus: "editor",
    frame: 1,
    keys: [],
    approvals: [],
    moves: [],
    clicks: [],
    x: 500,
    reviewMode,
  };
  const driver = {
    typing: () => false,
    move: (p) => state.moves.push([p.x, p.y]),
    pressing: () => false,
    click(p) {
      state.clicks.push([p.x, p.y]);
      state.focus = "editor";
      state.frame++;
    },
    press: (key) => state.keys.push([state.focus, key]),
    type: (text) => state.keys.push([state.focus, text]),
    ...(platform === "win32" && {
      active: () => state.focus,
      // Windows named "<app>-<window>" belong to the same app.
      process: (window) => window && String(window).split("-")[0],
    }),
    ...(platform === "linux" && { keyboardTarget: async () => state.focus }),
  };
  const ipcMain = new EventEmitter();
  ipcMain.handle = () => {};
  const bounds = { x: 0, y: 0, width: 1000, height: 1000 };
  const mocks = {
    electron: {
      app: { requestSingleInstanceLock: () => false, quit() {}, on() {} },
      ipcMain,
      globalShortcut: { unregister() {}, isRegistered: () => false },
      systemPreferences: { isTrustedAccessibilityClient: () => true },
      screen: {
        getPrimaryDisplay: () => ({ bounds }),
        getCursorScreenPoint: () => ({ x: state.x, y: 500 }),
        dipToScreenPoint: (point) => point,
      },
    },
    "./native": driver,
    "./linux": { linux: () => driver },
    "./updates": { Updates: class {} },
    "./controls/platform": { platformAccess: () => ({ close() {} }) },
    "./controls/front": {
      ...require("../app/controls/front"),
      frontApp: () => null,
      frontWindow: () => state.answers?.shift() ?? state.focus,
    },
    "./controls/review": {
      reviewing: () => false,
      patchMatches: (a, b) => a === b,
      async approve({ step }) {
        state.approvals.push(step.action);
        if (step.action !== "click") await state.onReview?.();
        return true;
      },
    },
    "node:timers/promises": { setTimeout: async () => {} },
  };
  const filename = require.resolve("../app/main");
  const load = createRequire(filename);
  // Skip native startup and replace only the display, timing and input.
  const boot = compileFunction(
    readFileSync(filename, "utf8") +
      `\nconfig = { reviewMode: state.reviewMode };
      bar = { isDestroyed: () => false, isFocused: () => false, webContents: { send() {} } };
      visibility = { park: () => false, restore() {} };
      guard.read = async () => String(state.frame);
      guard.delay = async () => {};
      return { act, cancel, stop: () => ipcMain.emit("stop", { sender: bar.webContents }) };`,
    ["require", "process", "state"],
    { filename },
  );
  const api = boot(
    (name) => mocks[name] ?? load(name),
    { platform, env: {}, argv: [] },
    state,
  );
  return Object.assign(state, api, { driver });
}

const click = { action: "click", x: 500, y: 500 };
const type = { action: "type", text: "hello" };
const press = { action: "press", text: "enter" };
for (const platform of ["win32", "darwin", "linux"]) {
  for (const step of [type, press]) {
    test(
      platform + " blocks " + step.action + " if focus moves during approval",
      async () => {
        const desk = desktop(platform);
        desk.onReview = () => (desk.focus = "chat");
        const error = await desk.act([click, step]).catch((e) => e);
        assert.deepEqual(desk.approvals, ["click", step.action]);
        assert.deepEqual(desk.keys, []);
        assert.match(error.message, /target changed/);
      },
    );
    test(
      platform +
        " allows " +
        step.action +
        " in the window selected by a prior click",
      async () => {
        const desk = desktop(platform);
        desk.focus = "chat";
        await desk.act([click, step]);
        assert.deepEqual(desk.approvals, ["click", step.action]);
        assert(desk.keys.every(([window]) => window === "editor"));
        assert.equal(desk.keys.map(([, text]) => text).join(""), step.text);
      },
    );
  }
  test(platform + " rejects missing or lost keyboard focus", async () => {
    for (const before of [true, false]) {
      const desk = desktop(platform);
      if (before) desk.focus = null;
      else desk.onReview = () => (desk.focus = null);
      await assert.rejects(desk.act([press]), /target changed/);
      assert.deepEqual(desk.approvals, before ? [] : ["press"]);
      assert.deepEqual(desk.keys, []);
    }
  });
  test(
    platform + " still requires an unchanged screen and a live approval",
    async () => {
      for (const stop of [false, true]) {
        const desk = desktop(platform);
        desk.onReview = () => (stop ? desk.cancel() : desk.frame++);
        await assert.rejects(
          desk.act([type]),
          stop ? /aborted|Cancelled/ : /target changed/,
        );
        assert.deepEqual(desk.keys, []);
      }
    },
  );
}

test("Stop interrupts an X11 shortcut and releases its keys before the batch ends", async () => {
  const desk = desktop("linux");
  const started = Promise.withResolvers();
  const pendingKey = Promise.withResolvers();
  const held = new Set();
  const calls = [];
  desk.driver.press = linux({}, async (file, args, input, signal) => {
    assert.equal(file, "xdotool");
    calls.push(args);
    if (args[0] === "keyup") {
      assert.equal(signal, undefined);
      for (const key of args.slice(1)) held.delete(key);
      return;
    }
    for (const key of args.at(-1).split("+")) held.add(key);
    started.resolve();
    await pendingKey.promise;
    signal?.throwIfAborted();
    desk.keys.push(args.at(-1));
    held.clear();
  }).press;
  const pending = desk.act([
    { action: "press", text: "primary+shift+v" },
    type,
  ]);
  await Promise.race([started.promise, pending]);
  desk.stop();
  pendingKey.resolve();
  await assert.rejects(pending, /aborted|Cancelled/);
  assert.deepEqual(desk.keys, []);
  assert.deepEqual([...held], []);
  assert.deepEqual(desk.approvals, ["press"]);
  assert.deepEqual(calls, [
    ["key", "--clearmodifiers", "ctrl+shift+v"],
    ["keyup", "v", "shift", "ctrl"],
  ]);
});

test("Stop aborts a running X11 typing helper before any later step", async () => {
  const desk = desktop("linux");
  const started = Promise.withResolvers();
  const helper = Promise.withResolvers();
  desk.driver.type = (_text, signal) => {
    started.resolve(signal);
    return helper.promise;
  };
  const pending = desk.act([type, press]);
  const signal = await Promise.race([started.promise, pending]);
  desk.cancel();
  helper.resolve();
  await assert.rejects(pending, /aborted|Cancelled/);
  assert.equal(signal?.aborted, true);
  assert.deepEqual(desk.keys, []);
});

test("Stop and pointer takeover during a pending focus lookup prevent dispatch", async () => {
  for (const stop of [true, false]) {
    const desk = desktop("linux");
    const lookup = Promise.withResolvers();
    const waiting = Promise.withResolvers();
    desk.onReview = () => {
      desk.driver.keyboardTarget = async () => {
        waiting.resolve();
        return lookup.promise;
      };
    };
    const pending = desk.act([press]);
    await Promise.race([waiting.promise, pending]);
    if (stop) desk.cancel();
    else desk.x += 100;
    lookup.resolve("editor");
    await assert.rejects(pending, stop ? /aborted|Cancelled/ : /took control/);
    assert.deepEqual(desk.keys, []);
  }
});

// Opensky has its own pointer on a Mac and on Windows.
for (const platform of ["win32", "darwin"])
  test(platform + " keeps working while people move their mouse", async () => {
    const desk = desktop(platform);
    desk.onReview = () => (desk.x += 200);
    const far = { action: "click", x: 700, y: 300 };
    await desk.act([far, type]);
    assert.deepEqual(desk.clicks, [[700, 300]]);
    assert.equal(desk.keys.map(([, text]) => text).join(""), "hello");
    // The last move hands the mouse back. It isn't left on the target.
    assert.notDeepEqual(desk.moves.at(-1), [700, 300]);
  });
test("typing by hand, or a click into another window, still stops it", async () => {
  for (const platform of ["win32", "darwin"]) {
    const typing = desktop(platform);
    typing.driver.typing = () => typing.approvals.length > 0;
    await assert.rejects(typing.act([click]), /You took control/);
    assert.deepEqual(typing.clicks, []);
    const other = desktop(platform);
    other.onReview = () => {
      other.x += 200;
      other.focus = "chat";
    };
    await assert.rejects(other.act([type]), /target changed/);
    assert.deepEqual(other.keys, []);
  }
});
// A busy app can fail to name its window for a moment, often after a click.
test("darwin asks again when an app is too busy to name its window", async () => {
  for (const late of [0, 1]) {
    const desk = desktop("darwin");
    desk.focus = "7:3";
    desk.onReview = () => late && (desk.answers = ["7:0", "7:0"]);
    if (!late) desk.answers = ["7:0", "7:0"];
    await desk.act([type]);
    assert.deepEqual(desk.keys, [["7:3", "hello"]]);
  }
});
test("darwin still stops when the window is another one or stays unknown", async () => {
  for (const focus of ["7:4", "8:3", "7:0"]) {
    const desk = desktop("darwin");
    desk.focus = "7:3";
    desk.onReview = () => {
      desk.answers = ["7:0"];
      desk.focus = focus;
    };
    await assert.rejects(desk.act([type]), /target changed/);
    assert.deepEqual(desk.keys, []);
  }
});
test("darwin can type in an app that never names its window", async () => {
  const desk = desktop("darwin");
  desk.focus = "7:0";
  await desk.act([type]);
  assert.deepEqual(desk.keys, [["7:0", "hello"]]);
});
test("linux still stops when the mouse moves, because there is only one", async () => {
  const desk = desktop("linux");
  const { press } = desk.driver;
  desk.driver.press = (key) => (press(key), (desk.x += 200), desk.frame++);
  const tab = { action: "press", text: "tab" };
  await assert.rejects(desk.act([tab, tab]), /You took control/);
  assert.equal(desk.keys.length, 1);
});

// The fake desktop changes on events (a screen capture, a key landing), never
// on how many times Opensky asks which window is in front.
// `atCapture` runs when Opensky reads the screen, before any key is sent.
function onCapture(desk, change) {
  let changed = false;
  Object.defineProperty(desk, "frame", {
    get() {
      if (!changed) {
        changed = true;
        change();
      }
      return 1;
    },
  });
}
// `change` runs once `count` characters have landed.
function afterKeys(desk, count, change) {
  const type = desk.driver.type;
  desk.driver.type = (text) => {
    type(text);
    if (desk.keys.length === count) change();
  };
}
const hello = { action: "type", text: "hello" };

// An app swapping its own window (a splash, a new document) goes back to the
// model with the new screen instead of ending the session.
test("win32 hands back a window swap that happened before any key", async () => {
  for (const step of [type, press]) {
    const desk = desktop("win32", "never");
    onCapture(desk, () => (desk.focus = "editor-document"));
    const result = await desk.act([step, { action: "type", text: "later" }]);
    assert.match(
      result,
      /NOT DONE: step 1 \(\w+\) and 1 later step\(s\) did not run, because the active window changed\. Nothing from it was typed/,
    );
    assert.deepEqual(desk.keys, []);
    assert.deepEqual(desk.approvals, []);
  }
});
test("win32 hands back a window swap in the middle of typing", async () => {
  const desk = desktop("win32", "never");
  afterKeys(desk, 2, () => (desk.focus = "editor-document"));
  const result = await desk.act([hello, { action: "press", text: "enter" }]);
  assert.match(
    result,
    /NOT DONE: step 1 \(type\).*Only the first 2 of 5 characters were typed/,
  );
  assert.deepEqual(
    desk.keys.map(([window, key]) => window + ":" + key),
    ["editor:h", "editor:e"],
  );
});
test("win32 stops when the front window moves to another app", async () => {
  // Alt+Tab or a click into another app is a person, not an app swap.
  for (const when of ["capture", "typing"]) {
    const desk = desktop("win32", "never");
    const away = () => (desk.focus = "chat");
    if (when === "capture") onCapture(desk, away);
    else afterKeys(desk, 1, away);
    await assert.rejects(desk.act([hello]), /target changed/);
    assert(desk.keys.every(([window]) => window === "editor"));
  }
});
test("win32 still stops a window swap when a person is involved", async () => {
  // No window at all is ambiguous.
  const empty = desktop("win32", "never");
  onCapture(empty, () => (empty.focus = null));
  await assert.rejects(empty.act([hello]), /target changed/);
  assert.deepEqual(empty.keys, []);
  // The person is typing while the window changes. On Windows Opensky has its
  // own pointer, so keys and buttons are how a person takes over.
  const typing = desktop("win32", "never");
  onCapture(typing, () => {
    typing.focus = "editor-document";
    typing.driver.typing = () => true;
  });
  await assert.rejects(typing.act([hello]), /took control/);
  assert.deepEqual(typing.keys, []);
});
// The screen kept changing after the model's image (a dialog fading out)
// before any key: hand back in the same app, stop in another one.
test("win32 hands back a screen that changed before any key, in the same app", async () => {
  const desk = desktop("win32", "never");
  let n = 0;
  Object.defineProperty(desk, "frame", { get: () => n++ });
  const result = await desk.act([hello]);
  assert.match(
    result,
    /NOT DONE: step 1 \(type\).*no longer matched the image/,
  );
  assert.deepEqual(desk.keys, []);
});
test("win32 stops a changed screen when another app came to the front", async () => {
  const desk = desktop("win32", "never");
  let n = 0;
  Object.defineProperty(desk, "frame", {
    get: () => {
      if (n) desk.focus = "chat";
      return n++;
    },
  });
  await assert.rejects(desk.act([hello]), /target changed/);
  assert.deepEqual(desk.keys, []);
});
