#!/bin/sh
set -eu
cd "$(dirname "$0")/../.."
export PATH="$HOME/.local/bin:$PATH"
if [ -n "${1:-}" ]; then export ANDROID_NDK_HOME="$1"; fi
exec uv run --no-project --python /usr/bin/python3 python src/native/build.py
