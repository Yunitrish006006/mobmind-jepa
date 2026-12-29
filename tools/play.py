"""Launch a persistent, loopback-only single-player Fabric server with the tour."""
import json
import os
from pathlib import Path
import shutil
import socket
import tempfile

if __package__:
    from .tour import write_pack
else:
    from tour import write_pack

ROOT=Path(__file__).resolve().parents[1]
SERVER=ROOT/'server'
HOME=ROOT/'play-local'
PORT=25565


def prepare(home,jar,port):
    if 'eula=true' not in (SERVER/'eula.txt').read_text().splitlines():
        raise RuntimeError('An accepted server/eula.txt is required')
    marker=home/'.mobmind-play'
    if not home.exists():
        home.mkdir()
        marker.write_text('1\n')
    if home.is_symlink() or not marker.is_file() or marker.read_text()!='1\n':
        raise RuntimeError(f'Refusing to edit an unrelated folder: {home}')
    for name in ('mods','jepa','field/datapacks','tmp'):
        (home/name).mkdir(exist_ok=True,parents=True)
    if not (home/'libraries').exists():
        with tempfile.TemporaryDirectory(dir=home) as staging:
            folder=Path(staging)/'libraries'
            shutil.copytree(SERVER/'libraries',folder)
            folder.rename(home/'libraries')
    for name in ('eula.txt','fabric-server-launch.jar','server.jar','mods/fabric-api.jar','jepa/active.bin'):
        shutil.copyfile(SERVER/name,home/name)
    shutil.copyfile(jar,home/'mods/nano.jar')
    config=home/'jepa/settings.json'
    if not config.exists():
        config.write_text(json.dumps(dict(mode='FULL',species=[],chance=30,profile='AUTO',
                                          workers=2,budget=48,limit=96,memory='OFF')))
    (home/'server.properties').write_text(f"""server-ip=127.0.0.1
server-port={port}
online-mode=true
enable-rcon=false
enable-query=false
max-players=1
difficulty=normal
gamemode=creative
level-name=field
spawn-protection=0
pause-when-empty-seconds=60
sync-chunk-writes=false
view-distance=7
simulation-distance=5
motd=MobMind JEPA | 48 field stations | /safari
""")
    write_pack(home/'field/datapacks/mobmind.zip')


def check_port(port):
    # A clean stop with an online player can leave a TIME_WAIT socket.
    # Allow that connection to drain, but reject any live listener.
    with socket.socket() as sock:
        sock.setsockopt(socket.SOL_SOCKET,socket.SO_REUSEADDR,1)
        sock.bind(('127.0.0.1',port))
        sock.listen()


def main():
    social=os.environ.get('JEPA_PLAY_SOCIAL','off')
    if social not in ('off','familiar','alarm'):
        raise ValueError('JEPA_PLAY_SOCIAL must be off, familiar or alarm')
    check_port(PORT)
    prepare(HOME,ROOT/'build/candidate/nano.jar',PORT)
    os.chdir(HOME)
    java=str(ROOT/'tools/jdk/bin/java')
    print(f'Connect with Minecraft Java 26.4 at 127.0.0.1:{PORT} after "Done". '
          'On first start wait for "48 stations ready".',flush=True)
    os.execv(java,[java,'-Xms1G','-Xmx4G','-XX:ActiveProcessorCount=4',
                   '-Djava.io.tmpdir='+str(HOME/'tmp'),'-Djepa.ecology=on','-Djepa.tour=true','-Djepa.hud.fields=all',
                   '-Djepa.social='+social,'-jar','fabric-server-launch.jar','nogui'])


if __name__=='__main__':
    main()
