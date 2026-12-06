#!/usr/bin/env sh
# Configure core.hooksPath for the top-level repo and code submodules.
set -eu

ROOT=$(cd "$(dirname "$0")/../.." && pwd)

git -C "$ROOT" config core.hooksPath tools/git-hooks
for sub in hackios-xnu-kernel hackios-xnu-userland; do
    if [ -e "$ROOT/$sub/.git" ]; then
        git -C "$ROOT/$sub" config core.hooksPath ../tools/git-hooks
    fi
done

echo "Configured core.hooksPath for top-level and submodules."
