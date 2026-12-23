#!/bin/bash
set -eu
cd "$(dirname "$0")"
export PATH="$PWD/tools/jdk/bin:$PATH"
mkdir -p build/cp
# javac leaves removed nested classes behind on incremental builds.
classes=$(mktemp -d build/compile-XXXXXXXX)
trap 'rm -rf -- "$classes"' EXIT
unzip -oqj server/server.jar 'META-INF/versions/*/*.jar' 'META-INF/libraries/*.jar' -d build/cp
unzip -oqj server/mods/fabric-api.jar '*.jar' -d build/cp
unzip -oqj server/libraries/net/fabricmc/fabric-loader/0.20.1/fabric-loader-0.20.1.jar "META-INF/jars/mixinextras-fabric-*.jar" -d build/cp
mixin=$(find server/libraries/net/fabricmc/sponge-mixin -name '*.jar' -print -quit)
javac --release 25 -proc:none -cp "build/cp/*:server/libraries/net/fabricmc/fabric-loader/0.20.1/*:$mixin" -d "$classes" src/nano/*.java src/nano/mixin/*.java
jar cf build/nano.jar -C "$classes" . -C src fabric.mod.json -C src nano.mixins.json
cp build/nano.jar server/mods/nano.tmp
mv server/mods/nano.tmp server/mods/nano.jar
