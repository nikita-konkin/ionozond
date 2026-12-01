#!/bin/bash
#
# Print the build ID of a source tree in one line.
#
#   bash tools/build-id.sh [source-dir]
#
# The commit, the branch, whether the tree has local changes, and how far it
# is behind its upstream as last fetched. A console built from a tree that has
# not been pulled looks like any other build; this line is what tells them
# apart.
#
set -u
SRC="${1:-$(cd "$(dirname "$0")/.." && pwd)}"
if ! git -C "$SRC" rev-parse --is-inside-work-tree >/dev/null 2>&1; then
    echo "commit unknown (not a git checkout)"
    exit 0
fi
commit=$(git -C "$SRC" rev-parse --short HEAD)
branch=$(git -C "$SRC" symbolic-ref --quiet --short HEAD || echo "detached HEAD")
state="clean"
[ -n "$(git -C "$SRC" status --porcelain --untracked-files=no)" ] && state="local changes"
upstream=$(git -C "$SRC" rev-parse --abbrev-ref --symbolic-full-name '@{upstream}' 2>/dev/null)
if [ -z "$upstream" ]; then
    sync="no upstream"
else
    behind=$(git -C "$SRC" rev-list --count "HEAD..$upstream")
    ahead=$(git -C "$SRC" rev-list --count "$upstream..HEAD")
    sync=""
    [ "$behind" != 0 ] && sync="$behind behind $upstream"
    [ "$ahead" != 0 ] && sync="${sync:+$sync, }$ahead ahead of $upstream"
    [ -z "$sync" ] && sync="up to date with $upstream"
fi
echo "$commit on $branch, $state, $sync"
