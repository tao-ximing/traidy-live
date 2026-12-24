#!/bin/bash
# The newest MiniSkydive (../miniskydive-latest, unchanged) with DeepSeek and our own ears. ✕ on its bar ends everything.
cd "$(dirname "$0")"; export NO_PROXY=127.0.0.1,localhost
PY=../miniskydive-latest/.venv/Scripts/python.exe; KEY="$DEEPSEEK_API_KEY"; unset DEEPSEEK_API_KEY GEMINI_API_KEY
SKYDIVE_API_BASE_URL=https://api.deepseek.com/v1 SKYDIVE_MODEL=deepseek-flash SKYDIVE_API_TOKEN="$KEY" \
  "$PY" -u -X utf8 sky_ears.py serve --config ../miniskydive-latest/config.toml --target windows --live --port 8790 > runtime/sky_app/server.log 2>&1 &
SERVER=$!; trap 'kill $SERVER 2>/dev/null' EXIT
for i in $(seq 90); do curl -s --noproxy '*' -m 2 http://127.0.0.1:8790/v1/config >/dev/null && break; kill -0 $SERVER || exit 1; sleep 1; done
LOCALAPPDATA="$(cygpath -w "$PWD/runtime/sky_app")" "$PY" -u -X utf8 ../miniskydive-latest/windows/miniskydive_win.py --url ws://127.0.0.1:8790/v1/session > runtime/sky_app/window.log 2>&1
