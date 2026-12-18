const WebSocket = require("ws");
const { isDeepStrictEqual } = require("node:util");
const { setTimeout: delay } = require("node:timers/promises");
const { validate, local, rejection } = require("./commands");
const { matchLabel, readWords } = require("./pointing");
const { isLoud } = require("./speech");
const { google, router } = require("./gemini-wire");
const { liveModels } = require("./providers");

const jpeg = "data:image/jpeg;base64,";
const frameInterval = 1000;
const base64Bytes = (data) => Math.floor((data.length * 3) / 4);
const ids = (calls) => new Set(calls.map((c) => c.id));
const since = (start) =>
  start == null ? null : Math.round(performance.now() - start);

// Before the socket opens, a transport error says nothing about the API key.
// Match only known codes. The error text can contain a credential or URL.
function openingFailure(code) {
  switch (code) {
    case "ECONNREFUSED":
      return "The Gemini Live connection was refused. Check your network or proxy settings.";
    case "ENETUNREACH":
    case "EHOSTUNREACH":
    case "ENETDOWN":
      return "Could not reach Gemini Live. Check your network or proxy settings.";
    case "CERT_NOT_YET_VALID":
    case "CERT_HAS_EXPIRED":
    case "CERT_REVOKED":
    case "CERT_UNTRUSTED":
    case "CERT_REJECTED":
    case "CERT_SIGNATURE_FAILURE":
    case "DEPTH_ZERO_SELF_SIGNED_CERT":
    case "SELF_SIGNED_CERT_IN_CHAIN":
    case "UNABLE_TO_GET_ISSUER_CERT":
    case "UNABLE_TO_GET_ISSUER_CERT_LOCALLY":
    case "UNABLE_TO_VERIFY_LEAF_SIGNATURE":
    case "ERR_TLS_CERT_ALTNAME_INVALID":
      return "Could not verify the Gemini Live server certificate. Check your device clock or contact your network administrator.";
    default:
      return "Gemini Live connection failed. Try again.";
  }
}

// One capture at a time. Skip unchanged background frames.
// A tool result must never be paired with a frame taken before the action.
class ScreenStream {
  constructor(frame, send, error) {
    this.frame = frame;
    this.send = send;
    this.error = error;
    this.lastSent = -Infinity;
    this.controller = new AbortController();
  }
  close() {
    clearTimeout(this.timer);
    this.controller.abort();
    this.previous = null;
  }
  async update(inline = false) {
    const { signal } = this.controller;
    while (this.reading) await this.reading;
    if (signal.aborted) return;
    clearTimeout(this.timer);
    this.reading = this.capture(signal, inline);
    try {
      return await this.reading;
    } finally {
      this.reading = null;
      if (!signal.aborted && this.continuous)
        this.timer = setTimeout(
          () => this.update().catch(this.error),
          frameInterval,
        );
    }
  }
  async capture(signal, inline) {
    let frame = await this.frame(this.continuous);
    // Gemini's ordered content and tool responses accept an inline image.
    // This keeps a new observation tied to the exact request that needs it.
    if (inline && !signal.aborted) {
      if (!frame?.startsWith(jpeg))
        throw Error("Missing Gemini Live screen frame.");
      this.previous = frame;
      return frame.slice(jpeg.length);
    }
    if (signal.aborted || !frame || this.previous === frame) return;
    const wait = this.lastSent + frameInterval - performance.now();
    if (wait > 0) {
      // A just-completed action may still have the same view. In that case
      // we already returned above, without holding up the tool response.
      await delay(Math.ceil(wait), null, { signal }).catch(() => {});
      if (signal.aborted) return;
      frame = await this.frame(this.continuous);
    }
    if (signal.aborted || !frame || this.previous === frame) return;
    if (!frame.startsWith(jpeg))
      throw Error("Gemini Live needs a JPEG screen frame.");
    this.send(frame.slice(jpeg.length));
    this.lastSent = performance.now();
    this.previous = frame;
  }
}

class Gemini {
  constructor(key, callbacks, Socket = WebSocket) {
    Object.assign(this, callbacks);
    this.Socket = Socket;
    this.direct = this.provider === "gemini";
    if (!liveModels[this.provider]?.includes(this.model))
      throw Error("Choose a Gemini Live model in Settings.");
    if (
      !key ||
      (!this.direct && !key.startsWith("sk-or-")) ||
      (this.direct && key.startsWith("sk-"))
    )
      throw Error(
        this.direct
          ? "Add a Google Gemini API key in Settings."
          : "Add an OpenRouter API key in Settings.",
      );
    this.wire = (this.direct ? google : router)(
      key,
      this.model,
      this.preferences,
    );
    this.rate = this.wire.rate;
    this.seen = new Set();
    this.turns = 0;
    this.stats = {
      framesSent: 0,
      frameBytes: 0,
      audioBytes: 0,
      lastFrameAt: null,
      connects: 0,
    };
  }
  // Optional journal callback. Never pass frames, audio or keys to it.
  note(type, data = {}) {
    try {
      this.logEvent?.(type, data);
    } catch {
      // Logging must never break control flow.
    }
  }
  frameSent(data, kind) {
    this.stats.framesSent++;
    this.stats.frameBytes += base64Bytes(data);
    this.stats.lastFrameAt = performance.now();
    this.note("frame_sent", {
      kind,
      bytes: base64Bytes(data),
      turn: this.turn?.id ?? null,
    });
  }
  async voiceReady() {
    await this.connect();
  }
  connect() {
    if (this.closed) return Promise.resolve();
    return (this.connection ??= this.open());
  }
  open(retry = true) {
    const started = performance.now();
    this.stats.connects++;
    this.note("live_connect", {
      provider: this.provider,
      model: this.model,
      attempt: this.stats.connects,
      resuming: !!this.handle,
    });
    return new Promise((resolve, reject) => {
      const { url, headers } = this.wire;
      const ws = (this.ws = new this.Socket(url, {
        headers,
        perMessageDeflate: false,
        handshakeTimeout: 10000,
      }));
      const current = () => !this.closed && ws === this.ws;
      const fail = (message) => {
        if (!current()) return;
        if (this.ready) this.fail(message);
        else {
          reject(Error(message));
          this.disconnect();
        }
      };
      const setup = () => this.send(this.wire.setup(this.handle));
      this.finishConnect = resolve;
      this.timeout = setTimeout(
        () => fail("Gemini Live connection timed out."),
        15000,
      );
      const retryHandshake = () => {
        // No session was established, so no input or action is replayed.
        this.finishConnect = null;
        this.disconnect({ keepDeadline: true });
        const retrying = delay(400).then(() =>
          this.closed || this.connection !== retrying
            ? undefined
            : this.open(false),
        );
        this.connection = retrying;
        resolve(retrying);
      };
      let opened = false;
      ws.on("open", () => {
        opened = true;
        if (current() && this.direct) setup();
      });
      ws.on("error", (error) => {
        if (!current()) return;
        // The socket URL may contain a key. Never display the raw error.
        // ws emits a code-less handshake timeout before the setup timer fires.
        if (
          !opened &&
          (error?.code === "ETIMEDOUT" ||
            error?.message === "Opening handshake has timed out")
        )
          return fail("Gemini Live connection timed out.");
        switch (error?.code) {
          case "ECONNRESET":
            if (retry && !opened) return retryHandshake();
            return fail(
              "Gemini Live connection was reset. Check your network and try again.",
            );
          case "ENOTFOUND":
          case "EAI_AGAIN":
            return fail(
              "Could not resolve the Gemini Live server. Check your network and DNS.",
            );
          default:
            if (!opened) {
              const message = openingFailure(error?.code);
              return fail(this.tr?.(message) ?? message);
            }
            fail(
              "Gemini Live connection failed. Check your network and API key.",
            );
        }
      });
      ws.on("unexpected-response", (_, res) => {
        res.resume();
        if (!current()) return;
        if (retry && res.statusCode === 503) return retryHandshake();
        fail(
          {
            401: "Check your Gemini Live provider key.",
            402: "OpenRouter needs more credits.",
            403: "Check your API key and access to this Live model.",
            429: "Gemini Live rate limit reached. Try again shortly.",
            503: "Gemini Live is temporarily unavailable. Try again shortly.",
          }[res.statusCode] ||
            "Gemini Live refused the connection (" + res.statusCode + ").",
        );
      });
      ws.on("close", (code) => {
        if (current()) this.note("live_socket_closed", { code });
        fail(
          code === 1008 || code === 1007
            ? "Check your API key and access to " + this.model + "."
            : "Gemini Live disconnected. Start again to reconnect.",
        );
      });
      ws.on("message", (data) => {
        if (!current()) return;
        let event;
        try {
          event = this.wire.read(JSON.parse(data));
        } catch {
          return fail("Invalid Gemini Live message.");
        }
        if (event.usage) this.note("model_usage", { raw: event.usage });
        if (event.cost != null) this.note("provider_cost", { usd: event.cost });
        if (event.error)
          return fail(
            "Gemini Live request failed. Check model access and quota.",
          );
        if (event.setup) return setup();
        if (event.ready && !this.ready) {
          clearTimeout(this.timeout);
          this.ready = true;
          this.finishConnect = null;
          this.note("live_ready", { ms: since(started) });
          this.screen = new ScreenStream(
            this.frame,
            (data) => {
              this.send(this.wire.image(data));
              this.frameSent(data, "stream");
            },
            (e) => fail(e.message),
          );
          if (this.streaming) this.startVideo();
          resolve();
          return;
        }
        if (this.ready) this.receive(event).catch((e) => fail(e.message));
      });
    });
  }
  send(message) {
    if (this.ws?.readyState === 1) this.ws.send(JSON.stringify(message));
  }
  startVideo() {
    const screen = this.screen;
    screen.continuous = true;
    screen.update().catch((e) => {
      if (screen === this.screen) this.fail(e.message);
    });
  }
  audio(bytes) {
    if (this.closed || !this.ready) return;
    const data = Buffer.from(bytes);
    if (data.length !== this.rate / 25) return;
    if (!this.streaming) {
      this.streaming = true;
      this.startVideo();
    }
    // Bound the backlog on a slow uplink. Acting on seconds-old input is unsafe.
    if (this.ws.bufferedAmount > 1024 * 1024)
      return this.fail("Gemini Live upload stalled. Check your connection.");
    this.send(this.wire.audio(data.toString("base64")));
    this.stats.audioBytes += data.length;
    // OpenRouter can deliver speech_stopped without a speech_started event.
    // Cancel a running batch locally while the provider detects the new turn.
    if (!this.direct && this.turn) {
      this.loud = isLoud(data) ? this.loud + 1 : 0;
      if (this.loud >= 4) this.barge();
    }
  }
  begin(source = "voice") {
    this.turn?.controller.abort();
    const turn = (this.turn = {
      id: ++this.turns,
      source,
      startedAt: performance.now(),
      rounds: 0,
      reply: "",
      controller: new AbortController(),
    });
    this.note("turn_start", { turn: turn.id, source });
    this.loud = 0;
    this.arm();
    this.prepare?.();
    this.status("Thinking…");
    this.deadline(turn);
    return turn;
  }
  // Count only pauses after delivered characters. Reserving time for the
  // whole string would also extend approval waits and stalled actions.
  typingPause(ms) {
    if (this.turn?.pending) this.turn.pacing += ms;
  }
  deadline(turn) {
    clearTimeout(this.timer);
    turn.pacing = 0;
    const expire = () => {
      if (this.turn !== turn) return;
      if (turn.pacing) {
        this.timer = setTimeout(expire, turn.pacing);
        turn.pacing = 0;
        return;
      }
      this.fail("Gemini Live timed out. Start again to retry.");
    };
    this.timer = setTimeout(expire, 30000);
  }
  async ask(text) {
    if (this.closed) return;
    const turn = this.begin("text");
    this.note("user_text", { turn: turn.id, text });
    turn.preparing = true;
    await this.connect();
    if (this.turn !== turn) return;
    const data = await this.screen.update(this.direct);
    if (this.turn !== turn) return;
    if (!this.screen.previous?.startsWith(jpeg))
      throw Error("Gemini Live needs a JPEG screen frame.");
    if (data) this.frameSent(data, "with_request");
    this.expect(turn, text);
    const hint = this.observe && (await this.observe(this.screen.previous));
    if (this.turn !== turn) return;
    turn.observed = true;
    turn.preparing = false;
    for (const message of this.wire.text(
      hint ? hint + "\n" + text : text,
      data,
    ))
      this.send(message);
  }
  // Only constrain the next tool call. A transcript never triggers input by itself.
  expect(turn, raw) {
    if (turn.rounds || typeof raw !== "string") return;
    const text = raw
      .trim()
      .replace(/[.!?]+$/, "")
      .trim();
    const step = local(text, this.language);
    turn.builtin =
      step?.action === "scroll" || /^press space$/i.test(text) ? step : null;
    turn.target = /^(?:point (?:at|to)|highlight) (?:the )?(.{1,120})$/i.exec(
      text,
    )?.[1];
    if (turn.target && this.screen?.previous) {
      turn.reading = this.findLabel(
        this.screen.previous,
        turn.target,
        turn.controller.signal,
        turn,
      );
    }
  }
  // Transcript fragments refine the target on one frame. Read its words once
  // per turn, so the cache ends with the turn.
  findLabel(frame, text, signal, turn = {}) {
    if (turn.ocr?.frame !== frame)
      turn.ocr = { frame, words: this.readWords(frame, signal) };
    return turn.ocr.words.then(
      (r) => r && matchLabel(r.words, text, r.width, r.height),
    );
  }
  readWords(frame, signal) {
    return readWords(frame, signal);
  }
  async receive(e) {
    if (e.resume) this.handle = e.resume.resumable ? e.resume.newHandle : null;
    if (e.started) this.note("speech_start", { turn: this.turn?.id ?? null });
    if (e.spoken && !e.transcript)
      this.note("speech_end", { turn: this.turn?.id ?? null });
    if (e.interrupted)
      this.note("model_interrupted", { turn: this.turn?.id ?? null });
    if (e.cancelled?.length)
      this.note("tool_cancelled", {
        turn: this.turn?.id ?? null,
        ids: e.cancelled,
      });
    if (e.renew) {
      this.note("live_goaway");
      this.renew = true;
      return this.renewIfIdle();
    }
    if (e.cost != null) this.cost?.(e.cost);
    if (e.started) this.speaking = true;
    if (
      e.started ||
      e.interrupted ||
      e.cancelled?.some((id) => this.turn?.pending?.has(id))
    ) {
      this.barge();
      return;
    }
    if (e.spoken && this.streaming) {
      this.speaking = false;
      if (!this.turn) this.begin();
    }
    const turn = this.turn;
    // Never let a frame, a greeting or a late response initiate desktop input.
    if (!turn || turn.preparing) return;
    if (e.transcript && this.streaming) {
      if (turn.heard == null)
        this.note("transcript_first", {
          turn: turn.id,
          ms: since(turn.startedAt),
        });
      // Google streams input transcription in fragments; OpenRouter sends it whole.
      turn.heard = this.direct
        ? (turn.heard || "") + e.transcript
        : e.transcript;
      this.expect(turn, turn.heard);
    }
    if (e.delta) {
      if (!turn.firstOutputAt) {
        turn.firstOutputAt = performance.now();
        this.note("model_first_output", {
          turn: turn.id,
          ms: since(turn.startedAt),
        });
      }
      turn.reply += e.delta;
      this.status(turn.reply);
      // Audio playback can outlast the transcript by more than a second.
      if (!turn.previewed && !turn.rounds && turn.reply.trim()) {
        turn.previewed = true;
        this.preview?.(turn.reply);
      }
      this.deadline(turn);
    }
    if (e.calls?.length) return this.execute(turn, e.calls);
    if (e.done) {
      // Native NON_BLOCKING tools close the originating model turn before
      // generating a follow-up. The router folds the calls into response.done.
      if (turn.toolTurn) {
        turn.toolTurn = false;
        return;
      }
      if (turn.pending) return;
      turn.controller.abort();
      this.turn = null;
      clearTimeout(this.timer);
      this.turnEnd(turn, "done");
      this.done(turn.reply.trim() || "Done");
      this.renewIfIdle();
    }
  }
  turnEnd(turn, outcome, extra = {}) {
    if (!turn || turn.ended) return;
    turn.ended = true;
    this.note("turn_end", {
      turn: turn.id,
      source: turn.source,
      outcome,
      heard: turn.heard?.trim() || undefined,
      reply: turn.reply.trim() || undefined,
      rounds: turn.rounds,
      ms: since(turn.startedAt),
      ...extra,
    });
  }
  renewIfIdle() {
    if (!this.renew || this.turn || this.speaking || this.closed) return;
    this.renew = false;
    this.disconnect();
    this.connect().catch((err) => this.fail(err.message));
  }
  async execute(turn, calls) {
    if (calls.every((c) => this.seen.has(c.id))) return;
    const single = !!(turn.builtin || turn.target);
    if (single && turn.pending) return;
    if (turn.pending || turn.rounds + calls.length > 20)
      throw Error("Paused. Ask to continue.");
    const ids = new Set();
    let batches;
    try {
      for (const c of calls) {
        if (
          c.name !== "desktop" ||
          typeof c.id !== "string" ||
          !c.id ||
          ids.has(c.id) ||
          this.seen.has(c.id)
        )
          throw Error("Invalid Gemini Live tool call.");
        ids.add(c.id);
      }
      let invalid;
      batches = calls.map((c) => {
        try {
          return validate(c.args?.steps);
        } catch (e) {
          invalid ??= e;
          return null;
        }
      });
      if (invalid) {
        // Steps outside the tool's contract. Nothing runs, and the model is
        // told why, so it can pick a supported action. A spoken built-in or a
        // marking request has one exact answer, so it still stops.
        if (single) throw invalid;
        invalid.recoverable = true;
        throw invalid;
      }
    } catch (e) {
      // Record what the model asked for; the error alone can't explain it.
      this.note("tool_call_rejected", {
        turn: turn.id,
        calls: calls.map((c) => ({
          id: c?.id,
          name: c?.name,
          steps: c?.args?.steps,
        })),
        error: e.message,
      });
      if (e.recoverable) return this.reject(turn, calls, e.message);
      throw e;
    }
    if (!this.screen.previous)
      throw Error("Waiting for a screen image. Retry your request.");
    // Perceive-to-act: how old the newest frame the model had was when it
    // asked for this action, and how long since the request or last result.
    this.note("tool_call", {
      turn: turn.id,
      ids: [...ids],
      steps: batches,
      frameAgeMs: since(this.stats.lastFrameAt),
      sinceTurnStartMs: since(turn.startedAt),
      sinceLastResultMs: since(turn.resultsSentAt),
    });
    if (single) {
      const first = batches[0][0];
      if (turn.builtin) {
        if (first.action !== turn.builtin.action)
          throw Error("Action did not match the spoken command.");
        batches[0] = validate([turn.builtin]);
      } else if (!["label", "box"].includes(first.action)) {
        throw Error("A pointing request can only draw a marker.");
      } else batches[0] = [first];
    }
    // Live providers can retry an action with a new call ID before the
    // updated screen arrives. Don't apply an identical input twice.
    const repeat =
      batches.flat().some((s) => s.action !== "wait") &&
      isDeepStrictEqual(turn.previous, batches);
    if (repeat && turn.skipped) {
      this.turn = null;
      clearTimeout(this.timer);
      this.turnEnd(turn, "repeat_paused");
      this.done("Paused a repeated action. Ask to continue.");
      this.renewIfIdle();
      return;
    }
    turn.previous = batches;
    turn.skipped = repeat;
    turn.pending = ids;
    turn.toolTurn = this.direct;
    turn.rounds += calls.length;
    for (const id of ids) this.seen.add(id);
    const results = [];
    try {
      // Live audio has no initial text turn. Keep the first lookup local.
      if (!turn.observed && this.observe) {
        await this.observe(this.screen.previous, false);
        if (this.turn !== turn) return;
        turn.observed = true;
      }
      for (const [i, steps] of batches.entries()) {
        const skip = repeat || (i > 0 && single);
        let input = steps;
        if (!skip && turn.target && turn.reading) {
          const point = await turn.reading;
          if (this.turn !== turn) return;
          if (point)
            input = validate([
              { action: "label", text: turn.target, ...point },
            ]);
        }
        const actStart = performance.now();
        const output = skip
          ? "This action already ran. The duplicate was skipped. Stop and wait for a new request."
          : await this.act(input);
        if (this.turn !== turn) return;
        this.note("tool_result", {
          turn: turn.id,
          id: calls[i].id,
          skipped: skip,
          output: output || "Executed",
          ms: since(actStart),
        });
        results.push({
          id: calls[i].id,
          name: "desktop",
          response: { output: output || "Executed" },
        });
      }
      // The app already knows when an exact one-step request is complete.
      // Acknowledge it without asking the model to act or narrate again.
      if (single) {
        for (const message of this.wire.results(results, null, true))
          this.send(message);
        this.turn = null;
        turn.controller.abort();
        clearTimeout(this.timer);
        this.turnEnd(turn, "done");
        this.done(turn.target ? "Marked · " + turn.target : "Done");
        this.renewIfIdle();
        return;
      }
      this.arm();
      const data = await this.screen.update(this.direct);
      if (this.turn !== turn) return;
      const hint = this.observe && (await this.observe(this.screen.previous));
      if (this.turn !== turn) return;
      if (hint) results.at(-1).response.output += "\n" + hint;
      turn.pending = null;
      this.deadline(turn);
      for (const message of this.wire.results(results, data))
        this.send(message);
      if (data) this.frameSent(data, "with_result");
      turn.resultsSentAt = performance.now();
      this.note("tool_results_sent", {
        turn: turn.id,
        ids: results.map((r) => r.id),
      });
    } catch (e) {
      if (this.turn === turn) throw e;
    }
  }
  // Answer every call in a rejected group with the reason and a new frame.
  async reject(turn, calls, reason) {
    turn.rounds += calls.length;
    for (const c of calls) this.seen.add(c.id);
    const output = rejection(reason);
    const results = calls.map((c) => ({
      id: c.id,
      name: "desktop",
      response: { output },
    }));
    turn.pending = ids(calls);
    try {
      const data = await this.screen.update(this.direct);
      if (this.turn !== turn) return;
      // The model answers from this screen, so check its next step against it.
      const hint = this.observe && (await this.observe(this.screen.previous));
      if (this.turn !== turn) return;
      if (hint) results.at(-1).response.output += "\n" + hint;
      turn.pending = null;
      this.deadline(turn);
      for (const message of this.wire.results(results, data))
        this.send(message);
      if (data) this.frameSent(data, "with_result");
      turn.resultsSentAt = performance.now();
      this.note("tool_results_sent", {
        turn: turn.id,
        ids: results.map((r) => r.id),
        rejected: true,
      });
    } catch (e) {
      if (this.turn === turn) throw e;
    }
  }
  barge() {
    if (!this.turn) return;
    this.turnEnd(this.turn, "barge_in");
    this.turn.controller.abort();
    this.turn = null;
    clearTimeout(this.timer);
    this.cancel();
    this.done("Listening…");
  }
  interrupt() {
    this.turnEnd(this.turn, "interrupted");
    this.turn?.controller.abort();
    this.cancel();
    if (this.turn || this.speaking) {
      this.turn = null;
      this.speaking = false;
      this.handle = null;
      this.disconnect();
      if (this.streaming) this.connect().catch((e) => this.fail(e.message));
    }
  }
  disconnect({ keepDeadline = false } = {}) {
    clearTimeout(this.timeout);
    if (!keepDeadline) clearTimeout(this.timer);
    this.screen?.close();
    this.screen = null;
    this.ready = false;
    this.connection = null;
    const ws = this.ws;
    this.ws = null;
    ws?.close();
    this.finishConnect?.();
    this.finishConnect = null;
  }
  close() {
    if (!this.closed) {
      this.turnEnd(this.turn, "closed");
      const { lastFrameAt, ...stats } = this.stats;
      this.note("live_close", { ...stats, turns: this.turns });
    }
    this.turn?.controller.abort();
    this.closed = true;
    this.turn = null;
    this.disconnect();
    this.handle = null;
  }
  fail(message) {
    if (this.closed) return;
    this.note("live_error", { message, turn: this.turn?.id ?? null });
    this.turnEnd(this.turn, "error", { error: message });
    this.close();
    this.error(message);
  }
}
module.exports = { Gemini };
