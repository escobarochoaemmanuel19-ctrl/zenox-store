"""Rebuild the Zenox Store package from the official Gradle binary ZIP.
Google SDK files are fetched at installation time and never repackaged here.
"""
import hashlib
from pathlib import Path
import struct
import sys
from zipfile import ZipFile
import zlib

GRADLE = 'b2e9488498a2495d12f499d55c9a16fc48b1961ef051d384e13276e333de9f9b'
HERE = Path(__file__).resolve().parent
CHECK = HERE / 'zenox-android-check'
ENV = b"""ANDROID_HOME=/opt/sdk
ANDROID_SDK_ROOT=/opt/sdk
GRADLE_HOME=/opt/gradle
GRADLE_USER_HOME=/tmp/gradle
TMPDIR=/tmp
MALLOC_ARENA_MAX=1
HOME=/tmp
"""


def files(z):
    for entry in z.infolist():
        if not entry.is_dir():
            path = entry.filename.split('/', 1)[1]
            yield 'opt/gradle/' + path, z.read(entry)
    for path in ('sdk/platform-tools', 'sdk/build-tools/36.0.0', 'cli/bin'):
        yield 'opt/' + path + '/zenox.env', ENV
    yield 'opt/gradle.args', (CHECK / 'gradle.args').read_bytes()
    for filename in ('settings.gradle', 'build.gradle'):
        yield 'opt/check/' + filename, (CHECK / filename).read_bytes()


def blocks(z):
    block = bytearray()
    for name, data in files(z):
        path = name.encode('ascii')
        offset = 0
        while True:
            room = (1 << 20) - len(block) - 14 - len(path)
            if room <= 0:
                yield zlib.compress(block, 6)
                block.clear()
                continue
            chunk = data[offset:offset + room]
            block.extend(struct.pack('<HIII', len(path), len(data), offset, len(chunk)))
            block.extend(path)
            block.extend(chunk)
            offset += len(chunk)
            if offset == len(data):
                break
    if block:
        yield zlib.compress(block, 6)


def package(gradle, out):
    if hashlib.sha256(gradle.read_bytes()).hexdigest() != GRADLE:
        raise ValueError('Se requiere gradle-9.9.4-bin.zip con el SHA-256 oficial')
    out.mkdir(exist_ok=True)
    pins = []

    def save(name, data):
        (out / name).write_bytes(data)
        pins.append(f'{hashlib.sha256(data).hexdigest()}  {name}\n')

    save('ANDROID.APP', b'NAME=Android SDK\nCMD=linux runloop start /compat/linux/opt/sdk/platform-tools/adb version\n')
    save('SDK.LST', (HERE / 'android-sources.txt').read_bytes())
    with ZipFile(gradle) as z:
        for i, block in enumerate(blocks(z), 1):
            save(f'{i:04d}.z', block)
    (out / 'SHA256SUMS').write_text(''.join(pins), encoding='ascii')


if __name__ == '__main__':
    package(Path(sys.argv[1]), Path(sys.argv[2]))
