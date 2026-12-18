# Quick start

Traidy Live is built on [Opensky](https://github.com/saadkamal/opensky) 0.9.1 (MIT, licence kept in `LICENSE`). There are no credentials in the code or the packages. You bring your own model key.

## Windows (tested)

**Tested with:** Windows 11 Pro 26300, Node.js 22.22.2, Electron 45.7.0, Gemini Live.

1. **Prerequisites:** [Node.js 24](https://nodejs.org) (22 also works) and Git.
2. **Get the code:**
   ```powershell
   git clone https://github.com/tao-ximing/traidy-live; cd traidy-live; node scripts/check-lockfile.js; npm ci --ignore-scripts
   ```
3. **Model setup**, either way:
   - In the app: **Settings → Use an API key**, paste a Gemini API key. It is stored encrypted on this computer.
   - As an environment variable, see [settings.example.env](../../settings.example.env): `$env:GEMINI_API_KEY = "<your key>"` in the same terminal.
4. **Start (one command):** `npm start`
5. **Permissions:** Windows asks for the microphone the first time you speak. Allow it. Screen capture and desktop control need no extra permission on Windows.
6. **Use it:** press <kbd>Ctrl</kbd>+<kbd>Space</kbd> or click the bar, then speak or type the task.
7. **Stop:** click **Stop**, or press <kbd>Esc</kbd> (press it again within a second to hide the bar). Typing on the keyboard also stops it at once.

## Mac (not tested: no Mac was available)

These steps follow Opensky's official instructions. Requires Apple Silicon.

1. **Prerequisites:** [Node.js 24](https://nodejs.org) (or `brew install node@24`) and Git.
2. **Get the code:**
   ```sh
   git clone https://github.com/tao-ximing/traidy-live && cd traidy-live && node scripts/check-lockfile.js && npm ci --ignore-scripts
   ```
3. **Model setup:** as on Windows, in Settings or with `export GEMINI_API_KEY=<your key>`.
4. **Start (one command):** `npm start`
5. **Permissions:** in **System Settings → Privacy & Security**, turn on **Microphone**, **Screen & System Audio Recording** and **Accessibility** for the app (shown as Electron when run from source). Restart the app after changing them.
6. **Start and stop:** <kbd>⌃</kbd>+<kbd>Space</kbd> to start; **Stop** or <kbd>Esc</kbd> to stop.

To try the unmodified Opensky instead, download the signed and notarized `.dmg` from the [Opensky 0.9.1 release](https://github.com/saadkamal/opensky/releases/tag/v0.9.1). It does not include our changes.
