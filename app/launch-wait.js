// After an app is launched, wait until one of its windows is in front.
// Launching returns as soon as the process starts, long before a large app
// such as Word shows a window. Reporting success then hands the model a
// picture without the app, and it tries to open it again another way.
//
// `check` runs on every poll so a takeover, Stop or cancel still ends the
// wait at once. Nothing here sends input.
const POLL_MS = 100;
const TIMEOUT_MS = 8000;
// Splash screens (Word, Excel) come to the front first and are replaced by
// the real window. Only a window that stays in front this long counts.
const STEADY_MS = 800;

async function waitForNewWindow({
  before,
  active,
  ours,
  check,
  delay,
  now = () => performance.now(),
  timeout = TIMEOUT_MS,
  steady = STEADY_MS,
}) {
  const deadline = now() + timeout;
  let candidate = null;
  let since = 0;
  for (;;) {
    await check();
    const front = active();
    if (front && front !== before && !ours(front)) {
      if (front !== candidate) {
        candidate = front;
        since = now();
      } else if (now() - since >= steady) return "opened";
    } else candidate = null;
    if (now() >= deadline) return "timeout";
    await delay(POLL_MS);
  }
}

module.exports = { waitForNewWindow };
