#!/bin/bash
# Build the test mod only. Never install into the configured server.
set -eu
cd "$(dirname "$0")"
mkdir -p build
export TMPDIR="$PWD/build"
exec 9>build/play.lock
flock -n 9 || { echo 'The local play server is already starting or running.' >&2; exit 1; }
./build.sh --candidate
exec python3 -B tools/play.py
