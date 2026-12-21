#!/bin/bash
set -eu
cd "$(dirname "$0")/../.."
mkdir -p build/cloud
tools/jdk/bin/javac -proc:none -cp "build/cp/*:$(find server/libraries/net/fabricmc/sponge-mixin -name '*.jar' -print -quit)" -d build/cloud tools/cloud/DiscoveryProxy.java
tools/jdk/bin/jar cf build/proxy.jar -C build/cloud . -C tools/cloud fabric.mod.json -C tools/cloud workspace.mixins.json
mv build/proxy.jar server/mods/workspace_proxy.jar
