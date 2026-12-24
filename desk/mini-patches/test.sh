#!/bin/bash
# The whole test suite of mini in parallel, one process a file; prints failures and the sums.
cd "$(dirname "$0")/../../mini"; PY=../miniskydive-latest/.venv/Scripts/python.exe; T=$(mktemp -d)
for f in tests/test_*.py; do (PYTHONPATH=src "$PY" -m pytest -q -p no:cacheprovider "$f" > "$T/$(basename "$f").txt" 2>&1; echo $? >> "$T/$(basename "$f").txt") & done; wait
for f in "$T"/*.txt; do [ "$(tail -1 "$f")" = 0 ] || { echo "== $f"; grep -E "^(FAILED|ERROR|E  )" "$f" | head -20; }; done
grep -hE "passed|failed" "$T"/*.txt | grep -oE "[0-9]+ (passed|failed|skipped)" | awk '{s[$2]+=$1} END{for(k in s) printf "%s %s  ",s[k],k; print ""}'
