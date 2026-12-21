#!/bin/bash
set -eu
cd "$(dirname "$0")"
args=()
if [[ -e server/mods/workspace_proxy.jar && -e /etc/ssl/certs/java/cacerts ]]; then
    args+=("-Djavax.net.ssl.trustStore=/etc/ssl/certs/java/cacerts")
fi
(
    cd server
    exec ../tools/jdk/bin/java "${args[@]}" -Xms1G -Xmx3G -jar fabric-server-launch.jar nogui "$@"
)
# Run offline only after a clean shutdown.
if [[ -x .venv/bin/python && -f server/jepa/reports/last.json ]] &&
   [[ -n "$(find server/jepa/data -name '*.jep' -newer server/jepa/reports/last.json -print -quit)" ]]; then
    .venv/bin/python training/train.py
fi
