#!/usr/bin/env python3
"""Append the isolated Firefox profile to the published Store package.

Writes one more block with defaults/pref/zenox.js and zenox.env (the sandbox and
Fission on, stage_firefox.py --isolation fission) and the catalog that includes
it. The published blocks keep their names and bytes, so kernels with an earlier
catalog still install the Firefox they know, and a kernel with this one updates
an installed Firefox by downloading only the new block.

  python3 scripts/package_firefox_isolated.py build/zenox-store-pub/firefox \\
      --pins kernel/src/store_catalog
"""
import argparse
import tempfile
import zlib
from pathlib import Path

if __package__:
    from . import package_zenox_store as store, stage_firefox as browser
else:
    import package_zenox_store as store
    import stage_firefox as browser

# Catalog of 153.8.0esr with apulse and the AAC/H.264 codecs.
BASE = "84c479a0e69863674f7034f470ce2a4e6f99805bbb5a8163e09329fa8b91b950"
BASE_LINES = 327
# zenox.env last: it is what turns the sandboxes on.
FILES = ("defaults/pref/zenox.js", "zenox.env")


def isolated_block():
    with tempfile.TemporaryDirectory() as tmp:
        overlay = Path(tmp) / "firefox"
        browser.isolation_overlay(overlay, "fission")
        block = bytearray()
        for rel in FILES:
            name = ("opt/firefox/" + rel).encode("ascii")
            data = (overlay / rel).read_bytes()
            block += store.HEADER.pack(len(name), len(data), 0, len(data)) + name + data
    assert len(block) <= store.LIMIT
    return bytes(block)


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("release", type=Path, help="carpeta firefox de una copia de zenox-store")
    parser.add_argument("--pins", type=Path, help="carpeta de catalogos del kernel")
    args = parser.parse_args()
    sums = args.release / "SHA256SUMS"
    lines = sums.read_text().splitlines(keepends=True)[:BASE_LINES]
    if store.digest("".join(lines).encode()) != BASE:
        raise SystemExit("Se requiere el catalogo de Firefox ESR de 326 bloques")
    name = f"{BASE_LINES:04}.z"
    data = zlib.compress(isolated_block(), 6)
    (args.release / name).write_bytes(data)
    lines.append(f"{store.digest(data)}  {name}\n")
    sums.write_text("".join(lines))
    if args.pins:
        (args.pins / "firefox.sha256").write_text("".join(lines))
    print(f"{name}: {len(data)} bytes; {len(lines) - 1} bloques")


if __name__ == "__main__":
    main()
