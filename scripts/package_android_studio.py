"""Build the Zenox index from the official Linux archive, without republishing it."""
import hashlib
from pathlib import Path
import struct
import sys
import tarfile
import zlib

ARCHIVE = "2026.2.3.7/android-studio-rabbit3-patch1-linux.tar.gz"
EXPECTED = "f2f7667e61226e0550d41f3382cd3da68774464b99146d5daa2e744bfda9cad9"
BLOCK = 2 * 1024 * 1024
REQUIRED = {"bin/studio", "bin/studio64.vmoptions", "jbr/bin/java", "jbr/bin/javac",
            "jbr/lib/modules", "jbr/lib/server/libjvm.so", "jbr/lib/libawt_xawt.so"}
ENV = b"""JAVA_HOME=/opt/android-studio/jbr
LD_LIBRARY_PATH=/opt/android-studio/jbr/lib:/opt/android-studio/jbr/lib/server:/lib/x86_64-linux-gnu:/usr/lib/x86_64-linux-gnu
HOME=/tmp
LANG=C.UTF-8
JAVA_TOOL_OPTIONS=-Dsun.java2d.xrender=false -Dsun.java2d.opengl=false -Dsun.java2d.pmoffscreen=false
ANDROID_HOME=/opt/sdk
ANDROID_SDK_ROOT=/opt/sdk
GRADLE_HOME=/opt/gradle
GRADLE_USER_HOME=/tmp/gradle
TMPDIR=/tmp
MALLOC_ARENA_MAX=1
"""


def index(archive):
    whole = hashlib.sha256()
    hashes = []
    with archive.open('rb') as stream:
        while data := stream.read(BLOCK):
            whole.update(data)
            hashes.append(hashlib.sha256(data).hexdigest())
    if whole.hexdigest() != EXPECTED:
        raise ValueError("SHA-256 incorrecto para " + ARCHIVE)
    entries = []
    names = set()
    with tarfile.open(archive, "r|gz") as tar:
        for entry in tar:
            if entry.isdir():
                continue
            if not entry.isfile() or not entry.name.startswith('android-studio/'):
                raise ValueError(entry.name)
            path = entry.name.split('/', 1)[1]
            if (len(entry.name.encode('ascii')) + len('/compat/linux/opt/') >= 192
                    or path.lower() in names or '..' in path.split('/')):
                raise ValueError(path)
            names.add(path.lower())
            entries.append(f"{entry.offset_data} {entry.size} {path}")
        while tar.fileobj.read(BLOCK):
            pass
        decoded = tar.fileobj.tell()
    if REQUIRED - names:
        raise ValueError("Faltan componentes del IDE o del JDK")
    header = f"{archive.stat().st_size} {decoded} {ARCHIVE}"
    return zlib.compress(('\n'.join([header, *hashes, *entries]) + '\n').encode('ascii'), 9)


def config(name, data):
    path = ('opt/android-studio/' + name).encode('ascii')
    return struct.pack('<HIII', len(path), len(data), 0, len(data)) + path + data


def package(archive, out):
    manifest = index(archive)
    out.mkdir(exist_ok=True)
    env = config("jbr/bin/zenox.env", ENV)
    env += config("bin/zenox.env", ENV + b"STUDIO_JDK=/opt/android-studio/jbr\n")
    payload = {
        "STUDIO.APP": b"NAME=Android Studio\nCMD=linux runloop startx /compat/linux/opt/android-studio/bin/studio\n",
        "STUDIO.IDX": manifest,
        "0001.z": zlib.compress(env, 9),
    }
    pins = []
    for name, data in payload.items():
        (out / name).write_bytes(data)
        pins.append(f"{hashlib.sha256(data).hexdigest()}  {name}\n")
    (out / 'SHA256SUMS').write_text(''.join(pins), encoding='ascii')


if __name__ == '__main__':
    package(Path(sys.argv[1]), Path(sys.argv[2]))
