"""Probe standalone HUD commands, targeting and viewer packets without the tour pack."""
import json
import subprocess
import zipfile

from ecology_population import digest, require, scale

PROBE=scale.ROOT/'tests/HudProbe.java'


def prepare(lab):
    subprocess.run([scale.ROOT/'tools/jdk/bin/javac','-proc:none','-cp',
                    str(lab/'mods/nano.jar')+':build/cp/*:server/libraries/net/fabricmc/fabric-loader/0.20.1/*',
                    '-d',lab,PROBE],check=True,cwd=scale.ROOT)
    with zipfile.ZipFile(lab/'mods/probe.jar','w') as jar:
        jar.writestr('fabric.mod.json',json.dumps(dict(schemaVersion=1,id='hud_probe',version='1.0.0',
                     environment='server',entrypoints=dict(server=['nano.HudProbe']))))
        jar.write(lab/'nano/HudProbe.class','nano/HudProbe.class')


def run(bench):
    rows=bench.query('fill 0 189 -1 36 193 8 air','hudprobe')
    require('hudprobe=pass' in rows,rows)
    return dict(probe_sha256=digest(PROBE),standalone=True,viewers=2)
