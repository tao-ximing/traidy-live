#!/bin/bash
# usage: loop.sh "<task>" "<allowed proc regex>" [inject_after_n "<text>"]
# env: RESUME=1 keep the current session; STRICT_FILES=1 stop on double-click/delete; STRICT_READONLY=1 stop on typing or setting-like clicks
# Proposes and executes steps; stops on done, a target outside the allowed apps, the desktop, an error, a repeat, or 25 steps.
cd "$(dirname "$0")"; export PYTHONIOENCODING=utf-8 BRAIN=gemini
TASK="$1"; ALLOW="$2"; INJ_N="${3:-0}"; INJ_T="$4"; HIST=""
[ -z "$RESUME" ] && python brain_step.py new "$TASK" --ocr >/dev/null
for i in $(seq 1 ${MAXSTEPS:-25}); do
  if [ "$INJ_N" -gt 0 ] && [ "$i" -eq $((INJ_N+1)) ]; then python brain_step.py say "$INJ_T"; fi
  if [ -n "$VOICE" ]; then  # spoken interjections since the last step
    NEWV=$(python voice_inbox.py take)
    if [ -n "$NEWV" ]; then
      echo "VOICE: $NEWV"
      echo "$NEWV" | grep -qiE '^(stop|停|停下|别动|cancel)' && { echo STOP-voice; break; }
      python brain_step.py say "$NEWV"
    fi
  fi
  out=$(python brain_step.py propose 2>&1)
  echo "$out" | grep -E "^ACTION|^target|Error"; echo "$out" | grep -A1 -E "^uia" | cut -c1-160; echo "$out" | grep -m1 -E "^thought" | cut -c1-200
  echo "$out" | grep -q "Traceback" && { echo STOP-error; break; }
  echo "$out" | grep -q '"tool": "done"' && { python brain_step.py exec >/dev/null 2>&1; echo DONE; break; }
  if echo "$out" | grep -q "^target"; then
    echo "$out" | grep "^target" | grep -q "Program Manager" && { echo STOP-desktop; break; }
    echo "$out" | grep "^target" | grep -qiE "on window: ($ALLOW) " || { echo STOP-review; break; }
  fi
  if echo "$out" | grep -q "^foreground" && ! echo "$out" | grep -q '"tool": "open_app"'; then
    echo "$out" | grep "^foreground" | grep -qiE "foreground: ($ALLOW) " || { echo STOP-foreground; echo "$out" | grep "^foreground"; break; }
  fi
  if [ -n "$STRICT_FILES" ]; then
    echo "$out" | grep "^ACTION" | grep -qE '"clicks": [23]' && { echo STOP-double-click-review; break; }
    echo "$out" | grep "^ACTION" | grep -qiE '"keys": "[^"]*(delete|del)' && { echo STOP-delete-review; break; }
  fi
  if [ -n "$STRICT_READONLY" ]; then
    echo "$out" | grep "^ACTION" | grep -qiE '"tool": "type"|%|scale|缩放|dropdown|combo|toggle|开关' && { echo STOP-readonly-review; echo "$out" | grep "^ACTION"; break; }
  fi
  if [ -n "$STRICT_SHOP" ]; then
    echo "$out" | grep "^ACTION" | grep -qiE 'cart|checkout|check out|buy|purchase|pay|place order|sign in|log in|login|account|购物车|结算|购买|支付|登录' && { echo STOP-shopping-brake; echo "$out" | grep "^ACTION"; break; }
    echo "$out" | grep "^ACTION" | grep -q '"tool": "open_app"' && { echo STOP-no-open-app-in-browser-test; break; }
  fi
  sig=$(echo "$out" | grep "^ACTION"); HIST="$HIST
$sig"
  LIM=4; echo "$sig" | grep -q "\"scroll\"" && LIM=8
  if ! echo "$sig" | grep -qE "read_text|look" && [ "$(echo "$HIST" | grep -cxF "$sig")" -ge $LIM ]; then echo STOP-repeat; break; fi
  r=$(python brain_step.py exec 2>&1); echo "  -> $r" | cut -c1-200
  echo "$r" | grep -qE "REFUSED|Traceback" && { echo STOP-refused; break; }
done
