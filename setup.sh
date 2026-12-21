#!/bin/bash
# Linux x86_64. Run in a fresh project directory.
set -euo pipefail
cd "$(dirname "$0")"
mkdir -p server/mods server/jepa/data tools
if [[ ! -x tools/jdk/bin/javac ]]; then
    if [[ -n "${JAVA_HOME:-}" && -x "$JAVA_HOME/bin/javac" ]]; then
        ln -s "$JAVA_HOME" tools/jdk
    else
        echo 'Please set JAVA_HOME to a JDK 25 installation.' >&2
        exit 1
    fi
fi
tools/jdk/bin/javac -version | grep -E '^javac 25([.]|$)'
fetch() {
    if [[ ! -e "$2" ]]; then
        curl --retry 3 -fsSL "$1" -o "$2.part"
        echo "$3  $2.part" | "$4" -c -
        mv "$2.part" "$2"
    fi
    echo "$3  $2" | "$4" -c -
}
hash=61082a6d523bb729ae1e775a0c3c74bdee576c27
fetch "https://piston-data.mojang.com/v1/objects/$hash/server.jar" server/server.jar "$hash" sha1sum
fetch 'https://maven.fabricmc.net/net/fabricmc/fabric-installer/1.1.2/fabric-installer-1.1.2.jar' tools/installer.jar 61e035bf7bf70153e127440ce34de47c9036f0a2d0c65d1529454bd35ceefe4f sha256sum
fetch 'https://maven.fabricmc.net/net/fabricmc/fabric-api/fabric-api/0.169.4+26.4/fabric-api-0.169.4+26.4.jar' server/mods/fabric-api.jar 789eaeb483dc47eb26946550e3df675c44051d92f7c5d1658a585e9c5fcc29a7 sha256sum
if [[ ! -f server/fabric-server-launch.jar ]]; then
    (cd server; ../tools/jdk/bin/java -jar ../tools/installer.jar server -mcversion 26.4 -loader 0.20.1)
fi
if [[ ! -e server/server.properties ]]; then
    printf '%s\n' server-ip=127.0.0.1 server-port=25565 online-mode=true pause-when-empty-seconds=-1 \
      motd=MC-JEPA-Nano level-seed=2071 view-distance=5 simulation-distance=4 > server/server.properties
fi
./build.sh
if [[ "${1:-}" == '--training' ]]; then
    export UV_CACHE_DIR="$PWD/build/uv"
    if [[ ! -e .venv/bin/python ]]; then uv venv .venv --python 3.12; fi
    uv pip install --python .venv/bin/python numpy==2.5.5 torch==2.9.1+cpu --index-url https://download.pytorch.org/whl/cpu --extra-index-url https://pypi.org/simple --index-strategy unsafe-best-match --system-certs
fi
if [[ ! -e server/eula.txt ]]; then
    echo "Review https://www.minecraft.net/eula before setting eula=true in server/eula.txt."
fi
