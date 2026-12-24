#!/bin/bash
# Voice conversation driver. Each finished sentence from voice_inbox.jsonl:
#  - "stop"/"停" while idle: ignored (during a run loop.sh stops on it);
#  - within FOLLOW_S seconds of the last run: a follow-up in the same session (notes and history kept);
#  - otherwise: a new task.
# env: ALLOW (process regex), FRESH=1 ignore anything said before start, MAX_RUNS (default: forever), FOLLOW_S (default 300)
cd "$(dirname "$0")"; export PYTHONIOENCODING=utf-8
ALLOW="${ALLOW:-notepad.exe|winword.exe|excel.exe|calculatorapp.exe|applicationframehost.exe|explorer.exe|msedge.exe}"
FOLLOW_S="${FOLLOW_S:-300}"; RUNS=0
[ -n "$FRESH" ] && python voice_inbox.py skip
echo "listening..."
while [ -z "$MAX_RUNS" ] || [ "$RUNS" -lt "$MAX_RUNS" ]; do
  T=$(python voice_inbox.py wait)
  echo "$T" | grep -qiE '^(stop|停|停下|别动|cancel)' && { echo "IGNORED (idle): $T"; continue; }
  AGE=$(python -c "import os,time;print(int(time.time()-os.path.getmtime('runtime/brain_session.json')) if os.path.exists('runtime/brain_session.json') else 99999)")
  if [ "$AGE" -lt "$FOLLOW_S" ]; then
    echo "FOLLOW-UP: $T"; python brain_step.py say "$T"; VOICE=1 RESUME=1 ./loop.sh x "$ALLOW"
  else
    echo "TASK: $T"; VOICE=1 ./loop.sh "$T" "$ALLOW"
  fi
  RUNS=$((RUNS+1))
done
