#!/bin/bash
# All tests, in Git Bash: the program (voice, mini, qura) and the evaluation (eval). Side by side, under a minute; no model is started.
cd "$(dirname "$0")"; TOP=$PWD; ANACONDA=~/anaconda3/python.exe; T=$(mktemp -d); export PYTHONUTF8=1
run() { cd "$TOP/$1" && "$ANACONDA" -m pytest -q -p no:cacheprovider > "$T/$1.txt" 2>&1 || touch "$T/bad"; }
one() { cd "$TOP/$1" && PYTHONPATH=../mini/src ../mini/.venv/Scripts/python.exe -m pytest -q -p no:cacheprovider "$2" > "$T/$1/$(basename "$2").txt" 2>&1 || touch "$T/bad"; }
mkdir -p "$T/mini" "$T/qura"
run voice & run eval &
for f in mini/tests/test_*.py qura/tests/test_*.py; do one "${f%%/*}" "${f#*/}" & done; wait  # one process for each file: some of them replace whole modules
for s in voice eval mini qura; do
  files=("$T/$s.txt"); [ -d "$T/$s" ] && files=("$T/$s"/*.txt)
  grep -hE "^(FAILED|ERROR|E  )" "${files[@]}" | head -30
  echo "$s: $(tail -qn 1 "${files[@]}" | grep -oE "[0-9]+ (passed|failed|skipped|errors?)" | awk '{s[$2]+=$1} END{for(k in s) printf "%s %s  ",s[k],k}')"
done
[ ! -e "$T/bad" ]
