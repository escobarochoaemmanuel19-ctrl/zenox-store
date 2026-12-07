"""Build the three LinuxRT Store packages from a staged ESP or a Zenox USB."""
import argparse
import hashlib
import json
import shutil
import struct
import zlib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
LIMIT = 1024 * 1024
HEADER = struct.Struct("<HIII")
APPS = {"firefox": "FIREFOX.APP", "gimp": "GIMP.APP", "libreoffice": "LOFFICE.APP"}


def distribution_paths(app):
    if app != "firefox":
        return json.loads((ROOT / "build" / app / "staged-files.json").read_text())
    upstream = ROOT / "build/firefox-esr/extract/firefox"
    if not (upstream / "firefox-bin").is_file():
        raise ValueError("Prepara Firefox con make stage-firefox")
    files = {"opt/firefox/" + p.relative_to(upstream).as_posix() for p in upstream.rglob("*")
             if p.is_file() and all(not part.startswith(".") for part in p.relative_to(upstream).parts)}
    files.update(["opt/firefox/zenox.env", "opt/firefox/defaults/pref/zenox.js",
                  "opt/firefox/distribution/policies.json", "tmp/ffprof/README.TXT",
                  "tmp/ffprof/compatibility.ini", "tmp/ffprof/startupCache/",
                  # Sound (scripts/stage_firefox.py): apulse's libpulse.so.0.
                  "usr/lib/x86_64-linux-gnu/libpulse.so.0", "usr/share/doc/apulse/copyright"])
    return files


def digest(data):
    return hashlib.sha256(data).hexdigest()


def package(app, shortcut, volume, output):
    out = output / app
    out.mkdir(parents=True)
    sums = []
    shortcut_data = (volume / shortcut).read_bytes()
    expected = (ROOT / "build/esp" / shortcut).read_bytes()
    if shortcut_data != expected or b"/compat/linux/" not in shortcut_data.lower():
        raise ValueError(f"Revisa el lanzador {shortcut}")
    (out / shortcut).write_bytes(shortcut_data)
    sums.append(f"{digest(shortcut_data)}  {shortcut}")
    buf = bytearray()
    total = 0
    files = 0

    def flush():
        if not buf:
            return
        name = f"{len(sums):04}.z"
        data = zlib.compress(buf, 6)
        (out / name).write_bytes(data)
        sums.append(f"{digest(data)}  {name}")
        buf.clear()

    for name in sorted(distribution_paths(app)):
        directory = name.endswith("/")
        rel = name.rstrip("/")
        if any(part in ("", ".", "..") for part in rel.split("/")) or not rel.isascii():
            raise ValueError(rel)
        # Profiles on a used USB contain personal state. Ship only factory defaults.
        source = ROOT / "build/esp" if rel.startswith("tmp/") else volume
        path = source / "COMPAT/LINUX" / rel
        name_bytes = rel.encode()
        overhead = HEADER.size + len(name_bytes)
        if directory:
            if LIMIT - len(buf) < overhead:
                flush()
            buf.extend(HEADER.pack(len(name_bytes), 0xffffffff, 0, 0) + name_bytes)
            continue
        size = path.stat().st_size
        offset = 0
        files += 1
        total += size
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
    print(f"{app}: {files} archivos, {total:,} bytes; {len(sums)-1} bloques", flush=True)
    return manifest


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("volume", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--pins", type=Path, help="directorio de catalogos para la compilacion de Zenox")
    args = parser.parse_args()
    pins = {}
    for app, shortcut in APPS.items():
        pins[app] = package(app, shortcut, args.volume, args.output)
    recipes = args.output / "scripts"
    recipes.mkdir()
    for name in ["stage_firefox.py", "stage_gimp.py", "stage_libreoffice.py",
                 "gimp-packages.json", "libreoffice-packages.json", "package_zenox_store.py"]:
        shutil.copyfile(ROOT / "scripts" / name, recipes / name)
    if args.pins:
        args.pins.mkdir(exist_ok=True, parents=True)
        for app, manifest in pins.items():
            (args.pins / (app + ".sha256")).write_text(manifest)


if __name__ == "__main__":
    main()
