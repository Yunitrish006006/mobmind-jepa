#!/bin/bash
set -eu
cd "$(dirname "$0")"
export TMPDIR="$PWD/build"
test_jar=${JEPA_TEST_JAR:-build/nano.jar}
# Bootstrap and persist only inside an isolated test directory. No Core runtime required.
if tools/jdk/bin/jar tf "$test_jar" | grep -q '^dev/totem/'; then
    echo "Compile-only TotemCore classes must not be packaged" >&2
    exit 1
fi
mkdir -p build/page-test
tools/jdk/bin/javac -proc:none -cp "$test_jar:build/cp/*" -d build/page-test \
    src/compileOnly/EntitySettingsProvider.java tests/SettingsPageTest.java
page_cp="$PWD/build/page-test:$(realpath "$test_jar"):$PWD/build/cp/*"
page_java="$PWD/tools/jdk/bin/java"
for ecology in off on; do
    (cd build/page-test && "$page_java" -ea -Djepa.ecology=$ecology -cp "$page_cp" nano.SettingsPageTest)
done
.venv/bin/python tests/test_training.py
tools/jdk/bin/javac -d build/test src/nano/Model.java src/nano/Memory.java tests/Parity.java tests/RolloutParity.java tests/MemoryTest.java src/nano/Mind.java tests/MindTest.java
tools/jdk/bin/java -ea -cp build/test nano.MemoryTest
tools/jdk/bin/javac -d build/test src/nano/Places.java tests/PlacesTest.java
tools/jdk/bin/java -ea -cp build/test nano.PlacesTest
tools/jdk/bin/javac -proc:none -cp 'build/test:build/cp/*' -d build/test tests/PlacesSize.java
printf '%s\n' 'Premain-Class: nano.PlacesSize' >build/size.mf
tools/jdk/bin/jar cfm build/size.jar build/size.mf -C build/test nano/PlacesSize.class
tools/jdk/bin/java -ea -javaagent:build/size.jar --add-opens java.base/java.util=ALL-UNNAMED \
    --add-opens java.base/java.lang=ALL-UNNAMED -cp 'build/test:build/cp/*' nano.PlacesSize
.venv/bin/python -m unittest discover -s tests -p test_capture_species.py
.venv/bin/python -m unittest discover -s tests -p test_species_dataset.py
.venv/bin/python -B -m unittest discover -s tests -p test_training_species.py
.venv/bin/python -B -m unittest discover -s tests -p test_habitats.py
.venv/bin/python -B -m unittest discover -s tests -p test_multistep.py
.venv/bin/python -B -m unittest discover -s tests -p test_banks.py
.venv/bin/python -B -m unittest discover -s tests -p test_training_banks.py
.venv/bin/python -B -m unittest discover -s tests -p test_exposure.py
.venv/bin/python -B -m unittest discover -s tests -p test_training_exposure.py
.venv/bin/python -B -m unittest discover -s tests -p test_wolf_transfer.py
.venv/bin/python -B -m unittest discover -s tests -p test_skill_trial.py
tools/jdk/bin/javac -d build/test src/nano/FoodSearch.java tests/FoodSearchTest.java
tools/jdk/bin/java -ea -cp build/test nano.FoodSearchTest
tools/jdk/bin/java -ea -Djepa.foodSearch=on -cp build/test nano.FoodSearchTest
tools/jdk/bin/javac -d build/test src/nano/HuntSearch.java tests/HuntSearchTest.java
tools/jdk/bin/java -ea -cp build/test nano.HuntSearchTest
tools/jdk/bin/java -ea -Djepa.huntSearch=on -cp build/test nano.HuntSearchTest
tools/jdk/bin/javac -d build/test src/nano/Social.java tests/SocialTest.java
tools/jdk/bin/java -ea -cp build/test nano.SocialTest
.venv/bin/python -B -m unittest discover -s tests -p 'test_herd*.py'
.venv/bin/python -B -m unittest discover -s tests -p test_social_cost.py
.venv/bin/python -B -m unittest discover -s tests -p 'test_core_*.py'
.venv/bin/python -B -m unittest discover -s tests/steady -p 'test_*.py'
.venv/bin/python -B -m unittest discover -s tests -p test_hunt_report.py
.venv/bin/python -m unittest discover -s tests -p test_memory_report.py
.venv/bin/python -m unittest discover -s tests -p test_scale_compare.py
.venv/bin/python -B -m unittest discover -s tests -p test_movement_report.py
.venv/bin/python -m unittest discover -s tests -p 'test_spatial_*.py'
.venv/bin/python -m unittest discover -s tests -p test_completion.py
.venv/bin/python -m unittest discover -s tests -p test_behavior.py
.venv/bin/python -B -m unittest discover -s tests -p test_compare_species.py
.venv/bin/python -m unittest discover -s tests -p test_behavior_profile.py
tools/jdk/bin/java -ea -cp build/test nano.MindTest
tools/jdk/bin/javac -proc:none -cp "build/test:build/cp/*" -d build/test tests/MindSaveTest.java
tools/jdk/bin/java -ea -cp "build/test:build/cp/*" nano.MindSaveTest
tools/jdk/bin/javac -d build/test src/nano/Needs.java src/nano/Goals.java src/nano/PathRetry.java tests/NeedsTest.java tests/PathRetryTest.java
tools/jdk/bin/java -ea -cp build/test nano.PathRetryTest
tools/jdk/bin/java -ea -cp build/test nano.NeedsTest
tools/jdk/bin/javac -cp build/test -d build/test src/nano/Nutrition.java src/nano/FoodStock.java tests/NutritionTest.java tests/FoodStockTest.java
tools/jdk/bin/java -ea -cp build/test nano.NutritionTest
tools/jdk/bin/java -ea -cp build/test nano.FoodStockTest
.venv/bin/python -B -m unittest discover -s tests -p 'test_ecology_*.py'
for input in server/jepa/reports/*.parity; do
    if test -f "$input"; then
        tools/jdk/bin/java -cp build/test nano.Parity "${input%.parity}.bin" "$input"
    fi
done
tools/jdk/bin/javac -d build/test src/nano/Scheduler.java tests/SchedulerTest.java
tools/jdk/bin/java -ea -cp build/test nano.SchedulerTest
tools/jdk/bin/javac -cp build/test -d build/test tests/ChoiceTest.java
for weights in server/jepa/active.bin server/jepa/previous.bin; do
    if test -f "$weights"; then
        tools/jdk/bin/java -ea -cp build/test nano.ChoiceTest "$weights"
    fi
done
tools/jdk/bin/javac -proc:none -cp "$test_jar:build/cp/*" -d build/test tests/VisionTest.java tests/SearchTest.java tests/PathMemoTest.java tests/SpeciesPlanTest.java tests/TransitionTest.java
tools/jdk/bin/java -ea -cp "build/test:$test_jar:build/cp/*" nano.TransitionTest
tools/jdk/bin/java -ea -cp "build/test:$test_jar:build/cp/*" nano.SpeciesPlanTest
tools/jdk/bin/java -ea -cp "build/test:$test_jar:build/cp/*" nano.VisionTest
tools/jdk/bin/java -ea -cp "build/test:$test_jar:build/cp/*" nano.SearchTest
tools/jdk/bin/java -ea -cp "build/test:$test_jar:build/cp/*" nano.PathMemoTest
tools/jdk/bin/javac -cp build/test -d build/test src/nano/Planner.java src/nano/Inference.java tests/PlannerTest.java tests/InferenceTest.java
previous=server/jepa/previous.bin
if ! test -f "$previous"; then
    # The research project ships only the active weights. Exercise model swaps
    # with a deterministic test fixture outside the server directory.
    previous=build/test/alternate.bin
    .venv/bin/python -B - "$previous" <<'PY'
from pathlib import Path
import sys
import torch
from training.model import JEPA

torch.manual_seed(61026)
Path(sys.argv[1]).write_bytes(JEPA().binary(61026))
PY
fi
tools/jdk/bin/java -ea -cp build/test nano.PlannerTest server/jepa/active.bin "$previous"
tools/jdk/bin/java -ea -cp build/test nano.InferenceTest server/jepa/active.bin
