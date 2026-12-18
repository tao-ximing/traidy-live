# Why Skydive (GPT-6.1 Terra) is ahead of Gemini Live, and how its live video works

**Terra is not a "live model". Skydive's live behaviour comes from how OpenAI runs it.** From OpenAI's announcement (openai.com/index/meet-skydive):

- Earlier computer use was a loop: take a screenshot, send it to the model, take another screenshot to see the result.
- Skydive streams live video of the whole desktop to the model, so it keeps seeing the screen, including while actions run. Speech streams straight in as audio tokens.
- To do this they rebuilt the inference stack to stream audio and images in real time, and rewrote the software that connects to the computer.
- Speed: 17 times (Default) and 26 times (Fastest) faster to react than before; about 2 minutes per OSWorld 2.1 task instead of 11, **with similar accuracy**.

So the **same Terra model, run so that frames, speech and actions interleave, became an order of magnitude faster with the same accuracy.** Terra is the fast, efficient member of the GPT-6 family, described as strong at image analysis and computer use. OpenAI does not say it was trained specifically for computer use. OpenAI has not published the frame rate, encoding or tokens per frame; the "5 Hz" quoted online is a user's estimate, not an official figure.

**Gemini Live:**

- The documentation says video input is **at most 1 frame per second**, as separate JPEGs, and not suited to fast-changing content.
- It is designed for **spoken conversation**: output is speech and tool calls are turn-based. The model sends an action and must wait for our result before it continues.
- So with Gemini Live, Opensky keeps streaming 1 fps video, but **each step is still "act, wait for a new frame, decide"**, essentially a screenshot loop. The original Opensky already returned a fresh frame with each tool result; we moved that frame into its own user turn so the model reads it at full detail (778a0f5). This is a limit of the Gemini Live API and cannot be fixed inside Opensky.

**Where the gap is:** mostly not how smart the model is. Our logs show the model notices its mistakes, retries and corrects itself. The gap is in two places:

1. **What it sees:** a scaled-down screen (our 3440-wide screen is sent 1440 wide, so one pixel covers about 2.4 screen pixels), at most one frame per second. It can't see small buttons, the cursor in a text box or the selected Excel cell clearly, so it misclicks and loses track of where its text went.
2. **The harness:** open-source projects can only build around the API, and every check in the harness can block a correct action. Many of our failures were the harness, not the model: "target changed" after approval, Alt+F4 refused and the task ended, the letters d and o treated as "delete" needing approval, speech cut to half a sentence. We removed or fixed most of these ([changes](changes.md)).

## Can it be replicated

Yes. What has to change is how the model runs inference, not the model, and not only the client. Skydive itself is the same Terra model with a different inference method.

- **The client** (capture, streaming, keyboard and mouse, safety checks): Opensky already does most of it. However good it gets, it only makes the screenshot loop a bit faster and more accurate.
- **The inference server:** Skydive's key is that new frames and speech keep flowing in while the model is generating actions. Public APIs such as Gemini Live are turn-based for tool calls and don't let you change that. The model has to run on an inference server you control (vLLM or SGLang), with its inference method changed.

**The hard parts:**

1. **Fine-tuning.** Open models were not trained on interleaved frames, speech and actions. openskydive ships LoRA adapters; in its continuous mode, Holo 3.1 4B completed 10 of 10 virtual-desktop tasks with keyboard input and 6 with separate speech recognition. Its author states that reliability on a real desktop is unverified.
2. **Compute.** The reference setup is one 12 GB NVIDIA GPU. SGLang and vLLM don't run on native Windows, so on Windows they run in WSL2. A Mac has no CUDA and can only be the client.
3. **Engineering.** Accepting new input during generation, updating the cache incrementally and running actions as they are generated are all changes inside the inference framework.

We did not deploy or test openskydive's continuous mode.

## Sources

- OpenAI: Meet Skydive (openai.com/index/meet-skydive)
- OpenAI: GPT-6.1 Terra System Card, section 10 (2026-12-14)
- Google: Gemini Live API documentation (video input at most 1 fps, audio 16 kHz PCM)
- openskydive: `README.md`, `QUICKSTART.md`, `docs/VLLM.md`, `docs/EVALUATION.md`
