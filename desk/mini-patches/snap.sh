#!/bin/bash
# snap.sh NAME: what changed in mini since the last snap, as NAME.patch (undo: git apply -R). Touches neither the index nor a branch.
cd "$(dirname "$0")"; D=$PWD; cd ../../mini; export GIT_INDEX_FILE=$(mktemp -u)
git read-tree HEAD; git add -A . 2>/dev/null; T=$(git write-tree); rm -f "$GIT_INDEX_FILE"
git diff --binary "$(cat "$D/last-tree" 2>/dev/null || git rev-parse 'HEAD^{tree}')" "$T" > "$D/$1.patch"; echo "$T" > "$D/last-tree"; echo "$1: $(grep -c '^diff' "$D/$1.patch") files"
