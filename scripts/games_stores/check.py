"""Verify the three packages against their source EXEs and compiled-in catalog."""
import hashlib
import os
from pathlib import Path
import struct
import zlib

root = Path(os.environ.get('ZENOX_ROOT', Path(__file__).resolve().parents[2]))
out = root / 'build/games'
for game in ('neon', 'luna', 'cumbre'):
    package = out/game
    pins = (root/f'kernel/src/store_catalog/{game}.sha256').read_bytes()
    assert pins == (package/'SHA256SUMS').read_bytes()
    records = [line.split('  ') for line in pins.decode().splitlines()]
    assert [name for digest,name in records] == [game.upper()+'.APP', '0001.z']
    for digest,name in records:
        assert hashlib.sha256((package/name).read_bytes()).hexdigest() == digest
    block = zlib.decompress((package/'0001.z').read_bytes())
    n, size, offset, count = struct.unpack_from('<HIII', block)
    path = block[14:14+n]
    assert path == f'opt/games/{game}.elf'.encode()
    assert (package/records[0][1]).read_bytes().splitlines()[1] == b'CMD=elfapp x11 /compat/linux/'+path
    elf = block[14+n:]
    assert offset == 0 and count == size == len(elf) and len(block) <= 1024**2
    assert elf == (out/(game+'.elf')).read_bytes() and elf[:6] == b'\x7fELF\x02\x01'
    pe = (out/(game+'.exe')).read_bytes()
    header = struct.unpack_from('<I',pe,60)[0]
    assert pe[header:header+6] == b'PE\0\0\x64\x86'
    text = header + 24 + struct.unpack_from('<H', pe, header+20)[0]
    assert pe[text:text+5] == b'.text'
    length,_,_,pos = struct.unpack_from('<IIII',pe,text+8)
    assert length and pe[pos:pos+length] in elf
    image = (root/f'kernel/src/gui/game_art/{game}.img').read_bytes()
    assert len(image) == 1024+320*180
    assert b''.join(image[4*i:4*i+4] for i in image[1024:]) == (out/(game+'.bgra')).read_bytes()
    print(game, 'OK', length, 'bytes of Win64 code preserved')
