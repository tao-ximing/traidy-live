# What we didn't check or couldn't solve

- **Mac was not tested at all**, and there is no Mac recording. The Mac quick-start steps come from Opensky's official instructions.
- **Local models were only partly tested.** Qwen4 typed was tested on one task (passed); spoken, 1 of 7 tasks passed. The recorded round used Gemini Live only. A local model takes 3 to 5 seconds per step, and local speech recognition hears noise as commands.
- The fix for lost line breaks (4861db8) came after the recorded round and has not been tested live.
- **Known bugs we did not fix:** false "target changed" pauses when typing or pressing keys, because the whole screen is compared (16 in one round); the model reporting success without checking; **Carry on** starting over from the beginning; what Gemini heard is not logged. We judged that more fixes on this path would not pay off; see [the recommendation](comparison.md).
- The Live and Stop hooks are marked in the code ([how](../traidy-hook.md)) but not yet moved out of the window code into their own module.
- No perceive-to-act benchmark script: the log has per-step timings, but nothing reports the median and slowest as asked.
- The dependency audit, packaging and signing were not run, and there is no double-click installer for our version.
- The recording is 14 min 54 s, longer than the 3-minute limit ([why](appendix/test-report.md#recording)).
