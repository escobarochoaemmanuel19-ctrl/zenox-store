"""Build the LINUXRT and SERVORT Store packages from the staged ESP.

Same block format as scripts/package_zenox_store.py (1 MiB zlib blocks of
`<HIII` records, SHA-256 pinned in kernel/src/store_catalog), but the paths are
relative to the package's own folder on the Zenox volume (LINUXRT, SERVORT)
and block 0 is a marker file the Store writes to the volume root when the
package is complete (LINUXRT.PKG, SERVORT.PKG).

LINUXRT: every manifest (RT*.LST) and the files they name, where the staged
ESP keeps them, plus BIN (ffmpeg for the video player, busybox) and XRES
(X11 app-defaults). Files no manifest names are left out.
SERVORT: the Servo launcher (SVRT0001.BIN) and its resources. It runs on
LINUXRT's libraries, so the Store and the installer require LINUXRT with it.

Usage: python3 scripts/package_zenox_runtime.py OUTPUT [--esp build/esp]
       [--pins kernel/src/store_catalog]
"""
import argparse
import hashlib
import re
import struct
import zlib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
LIMIT = 1024 * 1024
HEADER = struct.Struct("<HIII")
BUCKETS = ("LIB", "LIB64", "USR/LIB", "USR/LIB64", "BIN", "ETC", "USR/BIN")


def digest(data):
    return hashlib.sha256(data).hexdigest()


def visible(path, base):
    return path.is_file() and not any(p.startswith(".") for p in path.relative_to(base).parts)


def linuxrt_files(esp):
    base = esp / "LINUXRT"
    files = set()
    missing = []
    for manifest in sorted(base.glob("RT*.LST")):
        files.add(manifest.name)
        for line in manifest.read_text(errors="replace").splitlines():
            m = re.match(r"\s*\d+\s+(\S+)\s+<-\s+\S+", line)
            if not m:
                continue
            hits = [f"{d}/{m.group(1)}" for d in BUCKETS if (base / d / m.group(1)).is_file()]
            if not hits:
                missing.append(f"{manifest.name}: {m.group(1)}")
            files.update(hits)
    if missing:
        raise ValueError("Faltan archivos de LINUXRT:\n  " + "\n  ".join(missing[:20]))
    for folder in ("BIN", "XRES"):
        files.update(p.relative_to(base).as_posix() for p in (base / folder).rglob("*") if visible(p, base))
    if "RTBASE.LST" not in files:
        raise ValueError("build/esp/LINUXRT/RTBASE.LST no existe: ejecuta make uefi")
    return base, sorted(files)


def servort_files(esp):
    base = esp / "SERVORT"
    files = sorted(p.relative_to(base).as_posix() for p in base.rglob("*") if visible(p, base))
    if "SVRT0001.BIN" not in files:
        raise ValueError("build/esp/SERVORT/SVRT0001.BIN no existe")
    return base, files


PACKAGES = {
    "linuxrt": ("LINUXRT.PKG", linuxrt_files),
    "servort": ("SERVORT.PKG", servort_files),
}


def package(name, esp, output):
    marker_name, collect = PACKAGES[name]
    base, files = collect(esp)
    out = output / name
    out.mkdir(parents=True)
    total = sum((base / f).stat().st_size for f in files)
    marker = (f"ZENOX {name.upper()} PACKAGE\r\nFILES={len(files)}\r\nBYTES={total}\r\n").encode()
    (out / marker_name).write_bytes(marker)
    sums = [f"{digest(marker)}  {marker_name}"]
    buf = bytearray()

    def flush():
        if not buf:
            return
        block = f"{len(sums):04}.z"
        data = zlib.compress(buf, 6)
        (out / block).write_bytes(data)
        sums.append(f"{digest(data)}  {block}")
        buf.clear()

    for rel in files:
        if any(part in ("", ".", "..") for part in rel.split("/")) or not rel.isascii() or len(rel) > 255:
            raise ValueError(rel)
        path = base / rel
        name_bytes = rel.encode()
        overhead = HEADER.size + len(name_bytes)
        size = path.stat().st_size
        offset = 0
        with path.open("rb") as src:
            while True:
                if LIMIT - len(buf) <= overhead:
                    flush()
                count = min(size - offset, LIMIT - len(buf) - overhead)
                buf.extend(HEADER.pack(len(name_bytes), size, offset, count))
                buf.extend(name_bytes)
                data = src.read(count)
                if len(data) != count:
                    raise ValueError(f"El archivo cambio durante la copia: {path}")
                buf.extend(data)
                offset += count
                if offset == size:
                    break
    flush()
    manifest = "\n".join(sums) + "\n"
    (out / "SHA256SUMS").write_text(manifest)
    packed = sum((out / s.split("  ")[1]).stat().st_size for s in sums)
    print(f"{name}: {len(files)} archivos, {total:,} bytes -> {packed:,} bytes; {len(sums) - 1} bloques",
          flush=True)
    return manifest


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("output", type=Path)
    parser.add_argument("--esp", type=Path, default=ROOT / "build/esp")
    parser.add_argument("--pins", type=Path, help="kernel/src/store_catalog")
    args = parser.parse_args()
    for name in PACKAGES:
        manifest = package(name, args.esp, args.output)
        if args.pins:
            args.pins.mkdir(exist_ok=True, parents=True)
            (args.pins / f"{name}.sha256").write_text(manifest)


if __name__ == "__main__":
    main()
