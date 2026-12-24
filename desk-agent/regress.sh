#!/bin/bash
# T1-T7 on the current harness; one log per task; prints a summary line per task.
cd "$(dirname "$0")"; export PYTHONIOENCODING=utf-8
run() {  # name allow env... task
  local name="$1" allow="$2" task="$3"; shift 3
  rm -f runtime/eval_*.png
  env "$@" ./loop.sh "$task" "$allow" "${INJ_N:-0}" "$INJ_T" > "runtime/reg_$name.log" 2>&1
  cp runtime/brain_session.json "runtime/reg_${name}_session.json"
  python - "$name" <<'PY'
import json, sys, statistics as st
n = sys.argv[1]; S = json.load(open(f"runtime/reg_{n}_session.json", encoding="utf-8"))["steps"]
tot = [sum(v for k, v in s["timing"].items() if k.endswith("_s") and isinstance(v, (int, float))) for s in S if s.get("timing")]
ev = [s["_eval"] for s in S if s.get("_eval") is not None]
done = [s["action"].get("summary", "") for s in S if s["action"].get("tool") == "done"]
print(f"{n}: actions {len(S)}, total {round(sum(tot),1)} s, median {round(st.median(tot),1) if tot else 0} s/step | eval {ev[-1] if ev else '-'} | done: {done[-1][:160] if done else '-'}")
PY
  grep -E "^STOP" "runtime/reg_$name.log"
  sleep 2
}
run T1 'notepad.exe' 'Open Notepad and type three lines: "apple", "banana", "cherry", each on its own line. Then close Notepad without saving.'
run T2 'calculatorapp.exe|applicationframehost.exe|notepad.exe' 'Open Calculator, calculate 128 times 37, then open Notepad and type the result. Then close Calculator, and close Notepad without saving.'
run T3 'winword.exe' 'Open Word, create a new blank document, type the title "Weekly Plan", press Enter, then type "Monday: review" and "Tuesday: testing" on separate lines. Make the title bold. Then close Word without saving.'
run T4 'excel.exe' 'Open Excel and create a blank workbook. In A1 type "Item" and in B1 type "Price". In A2 to A4 type "Pen", "Book", "Bag" and in B2 to B4 type 3, 12, 25. In B5 add a formula that sums B2 to B4. Then close Excel without saving.'
run T5 'explorer.exe|applicationframehost.exe' 'Open File Explorer, go to the Documents folder, create a new folder named "opensky-test-b", then rename it to "opensky-test-b2". Then close File Explorer.' STRICT_FILES=1
run T6 'applicationframehost.exe|systemsettings.exe' 'Open Windows Settings, find the display scale setting for the main screen, and tell me the current value. Do not change anything. Then close Settings.' STRICT_READONLY=1
INJ_N=2 INJ_T='Change of plan: stop at 5, then add a last line that says "done", and close Notepad without saving.' run T7 'notepad.exe' 'Open Notepad and type the numbers 1 to 10, each on its own line.'
