#!/bin/bash
# publish.sh CLONE: fills CLONE (a clone of github.com/tao-ximing/traidy-live, made with `git clone -c core.autocrlf=false`) with what is committed in desk-next, desk-agent and mini,
# and with desk and README.md as they are. Replaces everything in it. Look at `git status` there, then commit and push yourself.
set -eu; cd "$(dirname "$0")/.."; TOP=$PWD; OUT=$(cd "$1" && pwd)
git -C "$OUT" remote get-url origin | grep -q "tao-ximing/traidy-live" || { echo "$OUT is not a clone of the GitHub repository"; exit 1; }
for d in desk-next desk-agent mini; do [ -z "$(git -C $d status --porcelain)" ] || { echo "$d has uncommitted changes"; exit 1; }; done
git -C "$OUT" config core.autocrlf false; git -C "$OUT" rm -rq --ignore-unmatch .
[ -z "$(ls -A "$OUT" | grep -vx .git)" ] || { echo "$OUT holds files that are not in git; use a fresh clone"; exit 1; }
part() { local d=$1; shift; mkdir -p "$OUT/$d"; git -C "$d" -c core.autocrlf=false archive HEAD -- . "$@" | tar -x -C "$OUT/$d"; }
part desk-next
part desk-agent ':!docs/handoff-to-codex-2026-12-20.md' ':!vendor/bin'
part mini ':!skydive-arena' ':!assets' ':!app' ':!android' ':!.github' ':!MiniSkydive_Technical_Report.pdf' ':!README.zh-CN.md'
cp -r desk "$OUT/"; cp README.md "$OUT/"
printf '%s\n' '*.sh text eol=lf' '*.cmd text eol=crlf' '*.patch -text' > "$OUT/.gitattributes"
printf '%s\n' runtime/ __pycache__/ '*.pyc' .venv/ .pytest_cache/ /bench/ /miniskydive/ /miniskydive-latest/ > "$OUT/.gitignore"
git -C "$OUT" -c core.safecrlf=false add -A; echo "$(git -C "$OUT" ls-files | wc -l) files, $(du -sh --exclude=.git "$OUT" | cut -f1)"
