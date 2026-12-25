#!/bin/bash
# All tests, in Git Bash: the program (voice, mini) and the evaluation (eval). Side by side, under a minute; no model is started.
cd "$(dirname "$0")"; TOP=$PWD; ANACONDA=~/anaconda3/python.exe; T=$(mktemp -d); export PYTHONUTF8=1
run() { cd "$TOP/$1" && "$ANACONDA" -m pytest -q -p no:cacheprovider > "$T/$1.txt" 2>&1 || touch "$T/bad"; }
one() { cd "$TOP/mini" && PYTHONPATH=src .venv/Scripts/python.exe -m pytest -q -p no:cacheprovider "$1" > "$T/mini/$(basename "$1").txt" 2>&1 || touch "$T/bad"; }
mkdir -p "$T/mini"
run voice & run eval &
for f in mini/tests/test_*.py; do one "${f#mini/}" & done; wait  # one process for each file: some of them replace whole modules
for s in voice eval mini; do
  files=("$T/$s.txt"); [ $s = mini ] && files=("$T"/mini/*.txt)
  grep -hE "^(FAILED|ERROR|E  )" "${files[@]}" | head -30
  echo "$s: $(tail -qn 1 "${files[@]}" | grep -oE "[0-9]+ (passed|failed|skipped|errors?)" | awk '{s[$2]+=$1} END{for(k in s) printf "%s %s  ",s[k],k}')"
done
[ ! -e "$T/bad" ]
