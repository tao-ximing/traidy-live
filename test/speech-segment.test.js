const test = require("node:test");
const assert = require("node:assert/strict");
const { Speech } = require("../app/speech");

// 20 ms blocks of 16 kHz PCM16 at a given level (RMS in sample units).
const RATE = 16000;
function block(level) {
  const data = Buffer.alloc(RATE / 25);
  for (let i = 0; i < data.length; i += 2)
    data.writeInt16LE(i % 4 ? level : -level, i);
  return data;
}
const seconds = (s) => Math.round(s * 50);
function listener() {
  const events = [];
  const speech = new Speech(
    () => events.push("start"),
    (audio) => events.push({ submit: audio }),
    () => {},
    RATE,
  );
  speech.useLocalTranscription(async () => "");
  const say = (level, s) => {
    for (let i = 0; i < seconds(s); i++) speech.push(block(level));
  };
  const submits = () => events.filter((e) => e.submit);
  return { speech, events, say, submits };
}

test("a pause inside a sentence does not end it", () => {
  const { say, submits } = listener();
  say(0, 1);
  say(3000, 1.2); // "Open Notepad and type apple,"
  say(0, 0.6); // thinking
  say(3000, 1); // "then close it without saving"
  assert.equal(submits().length, 0);
  say(0, 1);
  assert.equal(submits().length, 1);
});

test("the whole sentence, from its first word, goes to the recognizer", () => {
  const { say, submits } = listener();
  say(0, 1);
  say(3000, 1.2);
  say(0, 0.6);
  say(3000, 1);
  say(0, 1);
  // Both spoken parts and the pause between them are in one clip.
  const bytes = Buffer.from(submits()[0].submit.split(",")[1], "base64");
  assert.ok((bytes.length - 44 >= RATE * 2 * (1.2 + 0.6 + 1)) | 0);
});

test("a quiet speaker in a quiet room is heard", () => {
  const { say, events, submits } = listener();
  say(20, 2);
  say(250, 1.5);
  say(20, 1);
  assert.ok(events.includes("start"));
  assert.equal(submits().length, 1);
});

test("steady room noise does not keep a sentence open forever", () => {
  const { say, submits } = listener();
  say(600, 5); // fan or hum, learned as the floor
  say(6000, 1.5);
  say(600, 1.2);
  assert.equal(submits().length, 1);
});

test("a microphone that opens in the middle of a word still hears it", () => {
  const { say, events, submits } = listener();
  say(3000, 1.5);
  say(0, 1);
  assert.ok(events.includes("start"));
  assert.equal(submits().length, 1);
});
